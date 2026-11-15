"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { BackLink } from "@/components/BackLink";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { ReportProblem } from "@/components/ReportProblem";
import { api } from "@/lib/api";
import { CHECK_IN_MOOD_OPTIONS } from "@/lib/caregiving";
import { APP_LOCALE } from "@/lib/dates";
import { dailyMoods, GROUP_EMOJI, groupClass, hardStretch, isGoodMoment, shownMood } from "@/lib/mood";
import { localDay } from "@/lib/moodGreeting";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { CheckInMood, MoodEntry, MoodHistory } from "@/lib/types";

const DAYS_SHOWN = 30;

const GROUP_WORD = { okay: "mostly okay", tired: "mostly tired", low: "mostly low" } as const;

function dayHeading(day: string, now: Date): string {
  const today = localDay(now);
  const yesterday = localDay(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1));
  if (day === today) return "Today";
  if (day === yesterday) return "Yesterday";
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(APP_LOCALE, { weekday: "long", month: "long", day: "numeric" });
}

/**
 * The user's mood over time: what they chose and what I guessed, beside their
 * own words, with a way to correct or forget each one. Opened from Memories,
 * never pushed in a conversation (CareMirror, Shi et al. 2026, §7.3.2).
 */
export default function MoodPage() {
  const qc = useQueryClient();
  const history = useQuery({ queryKey: keys.mood, queryFn: () => api.moodHistory(DAYS_SHOWN) });
  const settings = useQuery(pageQueries.memories);
  const [goodOnly, setGoodOnly] = useState(false);
  const [correcting, setCorrecting] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);

  const update = (fn: (entries: MoodEntry[]) => MoodEntry[]) =>
    qc.setQueryData<MoodHistory>(keys.mood, (d) => d && { entries: fn(d.entries) });

  const correct = async (entry: MoodEntry, mood: CheckInMood) => {
    setBusy(entry.id);
    setNotice(null);
    try {
      const saved = await api.correctMood(entry.id, mood);
      update((entries) =>
        entries.map((e) =>
          e.id === entry.id ? { ...e, chosen: saved.chosen, chosen_source: saved.chosen_source, guessed: saved.guessed } : e,
        ),
      );
      setCorrecting(null);
      setAnnouncement(`Changed to ${CHECK_IN_MOOD_OPTIONS.find((o) => o.mood === mood)?.label}.`);
    } catch {
      setNotice("We could not change that mood. Please try again.");
    } finally {
      setBusy(null);
    }
  };

  const forget = async (entry: MoodEntry) => {
    setBusy(entry.id);
    setNotice(null);
    try {
      await api.forgetMood(entry.id);
      update((entries) => entries.filter((e) => e.id !== entry.id));
      setAnnouncement("Forgot that mood. The conversation itself is still saved.");
    } catch {
      setNotice("We could not forget that mood. Please try again.");
    } finally {
      setBusy(null);
    }
  };

  const now = new Date();
  const entries = history.data?.entries ?? [];
  const shown = goodOnly ? entries.filter(isGoodMoment) : entries;
  const byDay: { day: string; entries: MoodEntry[] }[] = [];
  for (const entry of shown) {
    const day = localDay(new Date(entry.created_at));
    const last = byDay.at(-1);
    if (last?.day === day) last.entries.push(entry);
    else byDay.push({ day, entries: [entry] });
  }
  const days = dailyMoods(entries, 14, now);

  return (
    <>
      <header className="panel-header">
        <BackLink />
        <h2 ref={heading} tabIndex={-1}>
          Your mood
        </h2>
      </header>
      <LiveAnnouncer message={announcement} />

      {notice && (
        <p className="notice error" role="alert">
          {notice} <ReportProblem area="memories" />
        </p>
      )}

      <div className="messages mood-page">
        <p className="mood-intro">
          How you’ve felt in your saved conversations over the last {DAYS_SHOWN} days: the moods you chose, and my
          guesses. Only you can see this, and you can correct or forget any of them.
        </p>
        {settings.data && !settings.data.mood_tracking_enabled && (
          <p className="mood-intro">
            Mood tracking is off, so nothing new is noted. You can turn it on in <Link href="/chat/memories">Memories</Link>.
          </p>
        )}

        {history.isPending && <p className="empty">Loading your mood…</p>}
        {history.isError && (
          <div className="empty" role="alert">
            <p>
              We could not load your mood. <ReportProblem area="memories" />
            </p>
            <button className="btn btn-primary" onClick={() => history.refetch()}>
              Try again
            </button>
          </div>
        )}

        {history.data && entries.length === 0 && (
          <p className="empty">Nothing noted yet. Moods appear here after saved conversations.</p>
        )}

        {history.data && entries.length > 0 && (
          <>
            {/* A worrying pattern gets a next step, never a verdict (CareMirror, §6.1.3, §6.2.2). */}
            {hardStretch(entries, now) && (
              <div className="notice mood-next-step" role="note">
                <p>
                  The last few days have looked hard. It can help to talk with someone you trust, or to{" "}
                  <Link href="/chat/groups">find a group</Link> of people in a similar situation.
                </p>
              </div>
            )}

            <section aria-labelledby="mood-days-title">
              <h3 id="mood-days-title">The last two weeks</h3>
              <ol className="mood-days">
                {days.map((d) => {
                  const label = d.date.toLocaleDateString(APP_LOCALE, { weekday: "short", month: "short", day: "numeric" });
                  return (
                    <li key={d.day} className="mood-day-item">
                      <span
                        className={`mood-day ${d.group ? `mood-chip-${groupClass(d.group)}` : "mood-day-empty"}`}
                        role="img"
                        aria-label={`${label}: ${d.group ? GROUP_WORD[d.group] : "nothing noted"}`}
                        title={`${label}: ${d.group ? GROUP_WORD[d.group] : "nothing noted"}`}
                      >
                        <span aria-hidden="true">{d.group ? GROUP_EMOJI[d.group] : "·"}</span>
                      </span>
                      <span className="mood-day-label" aria-hidden="true">
                        {d.date.toLocaleDateString(APP_LOCALE, { weekday: "narrow" })}
                      </span>
                    </li>
                  );
                })}
              </ol>
              <p className="mood-legend">
                <span>🙂 okay</span> <span>😴 tired</span> <span>😞 low</span> · days with nothing noted are blank
              </p>
            </section>

            <section aria-labelledby="mood-list-title">
              <div className="section-head">
                <h3 id="mood-list-title">Each time</h3>
                <div className="mood-filter" role="group" aria-label="Show">
                  <button type="button" className="btn" aria-pressed={!goodOnly} onClick={() => setGoodOnly(false)}>
                    All
                  </button>
                  <button type="button" className="btn" aria-pressed={goodOnly} onClick={() => setGoodOnly(true)}>
                    Good moments
                  </button>
                </div>
              </div>

              {shown.length === 0 && <p>No good moments noted in the last {DAYS_SHOWN} days.</p>}

              {byDay.map(({ day, entries: dayEntries }) => (
                <div key={day} className="mood-day-group">
                  <h4>{dayHeading(day, now)}</h4>
                  <ul className="mood-entries">
                    {dayEntries.map((entry) => {
                      const mood = shownMood(entry);
                      if (!mood) return null;
                      const time = new Date(entry.created_at).toLocaleTimeString(APP_LOCALE, {
                        hour: "numeric",
                        minute: "2-digit",
                      });
                      return (
                        <li key={entry.id} className="mood-entry">
                          <div className="mood-entry-head">
                            <span className={`mood-badge mood-chip-${groupClass(mood.group)}`}>
                              <span aria-hidden="true">{GROUP_EMOJI[mood.group]}</span> {mood.word}
                            </span>
                            <span className="mood-entry-meta">
                              {mood.guess ? "my guess" : "you chose"} · {time} ·{" "}
                              <Link href={`/chat/${entry.conversation_id}`}>{entry.conversation_title || "Conversation"}</Link>
                            </span>
                          </div>
                          {entry.user_words && <p className="mood-words">You wrote: “{entry.user_words}”</p>}
                          {correcting === entry.id ? (
                            <div className="check-in-moods" role="group" aria-label="How were you really?">
                              <p className="check-in-moods-label">How were you, really?</p>
                              {CHECK_IN_MOOD_OPTIONS.map((o) => (
                                <button
                                  key={o.mood}
                                  type="button"
                                  className={`mood-chip mood-chip-${o.mood}`}
                                  disabled={busy === entry.id}
                                  onClick={() => correct(entry, o.mood)}
                                >
                                  <span className="mood-emoji" aria-hidden="true">
                                    {o.emoji}
                                  </span>
                                  {o.label}
                                </button>
                              ))}
                              <button type="button" className="btn-link" onClick={() => setCorrecting(null)}>
                                Cancel
                              </button>
                            </div>
                          ) : (
                            <div className="mood-entry-actions">
                              <button
                                type="button"
                                className="btn-link"
                                disabled={busy === entry.id}
                                onClick={() => setCorrecting(entry.id)}
                              >
                                {mood.guess ? "Not right?" : "Change"}
                              </button>
                              <button
                                type="button"
                                className="btn-link"
                                disabled={busy === entry.id}
                                onClick={() => forget(entry)}
                              >
                                Forget this
                              </button>
                            </div>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            </section>
          </>
        )}
      </div>
    </>
  );
}
