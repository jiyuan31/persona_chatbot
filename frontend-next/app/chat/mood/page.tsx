"use client";

import { LoadingLine } from "@/components/LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { MenuIcon } from "@/components/MenuIcons";
import { ReportProblem } from "@/components/ReportProblem";
import { api } from "@/lib/api";
import { checkInEntries, feelingOf } from "@/lib/checkIn";
import { CHECK_IN_MOOD_OPTIONS, isCaregiver } from "@/lib/caregiving";
import { APP_LOCALE } from "@/lib/dates";
import {
  conversationMoods,
  dailyMoods,
  DAY_WORD,
  feelingsIn,
  GROUP_EMOJI,
  GROUP_WORD,
  groupClass,
  hardStretch,
  mainMood,
  monthCalendar,
  monthSentence,
  type DayMood,
  isGoodMoment,
  shownMood,
  stripWorthShowing,
  type ConversationMood,
} from "@/lib/mood";
import { CHECK_IN_FREQUENCY_OPTIONS, localDay, rememberCheckInFrequency } from "@/lib/moodGreeting";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { CheckInFrequency, CheckInMood, MemoryList, MoodCheckIn, MoodEntry, MoodHistory } from "@/lib/types";
import { Switch } from "@/components/Switch";
import { PageIntro } from "@/components/PageIntro";
import { WellbeingTabs } from "@/components/WellbeingTabs";
import { CHECK_IN_HREF } from "@/lib/appNav";

/** This month and the one before, so both have a month view: 31 to 62 days. */
function daysShown(now: Date): number {
  const firstOfLastMonth = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  return Math.ceil((now.getTime() - firstOfLastMonth.getTime()) / 86_400_000) + 1;
}

/** What the box above the list shows: the two-week strip, or a month calendar. */
type View = "weeks" | "month" | "lastMonth";

const MONTH_NAME = new Intl.DateTimeFormat(APP_LOCALE, { month: "long" });
// Sunday first, as the calendar (lib/mood.ts monthCalendar); 4 Jan 2026 was a Sunday.
const WEEKDAYS = Array.from({ length: 7 }, (_, i) => new Date(2026, 0, 4 + i)).map((d) => ({
  short: d.toLocaleDateString(APP_LOCALE, { weekday: "short" }),
  long: d.toLocaleDateString(APP_LOCALE, { weekday: "long" }),
}));

/** "8:44 pm", as in the conversation list (lib/dates.ts), not "20:44". */
const TIME = new Intl.DateTimeFormat(APP_LOCALE, { hour: "numeric", minute: "2-digit", hour12: true });
const timeOf = (iso: string) => TIME.format(new Date(iso));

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
 * own words, with a way to correct or forget each one. Check-in's second tab (and Memories),
 * never pushed in a conversation (CareMirror, Shi et al. 2026, §7.3.2).
 */
/** "Mood tracking is on · I ask once a day": the folded settings at a glance. */
function settingsSummary(settings: MemoryList): string {
  if (!settings.mood_tracking_enabled) return "Mood tracking is off";
  const how = {
    daily: "I ask once a day",
    few_times_a_week: "I ask a few times a week",
    on_request: "I ask only when you bring it up",
  }[settings.check_in_frequency ?? "daily"];
  return `Mood tracking is on · ${how ?? "I ask once a day"}`;
}

export default function MoodPage() {
  const qc = useQueryClient();
  const history = useQuery({ queryKey: keys.mood, queryFn: () => api.moodHistory(daysShown(new Date())) });
  const settings = useQuery(pageQueries.memories);
  // Mood check-ins (app/chat/check-in): in the strip and calendar beside the
  // moods from conversations, and listed on their own.
  const checkIns = useQuery(pageQueries.checkIns);
  const profile = useQuery({ queryKey: keys.profile, queryFn: api.profile, staleTime: 5 * 60_000 });
  const caregiver = isCaregiver(profile.data?.values);
  const [savingFrequency, setSavingFrequency] = useState(false);
  const [goodOnly, setGoodOnly] = useState(false);
  // null until the user picks one: then the first view that has something to show.
  const [chosenView, setChosenView] = useState<View | null>(null);
  // Days the user opened or closed in the list; the rest follow the default (only the newest open).
  const [openDays, setOpenDays] = useState<Record<string, boolean>>({});
  const [correcting, setCorrecting] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const [switching, setSwitching] = useState(false);
  // Marked by the page, not CSS :target, which in-app navigation does not set.
  const [markSetting, setMarkSetting] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  // Set by #mood-tracking: show and focus the switch once the fold has opened.
  const focusSwitch = useRef(false);

  useEffect(() => heading.current?.focus(), []);
  // Opened at the Mood tracking switch (#mood-tracking, a conversation's "Turn
  // this off on Your mood", PrivacyMode MOOD_SETTING_HREF): once the switch is
  // on the page, bring it into view and focus it instead of the heading.
  const settingLoaded = Boolean(settings.data);
  useEffect(() => {
    if (!settingLoaded || window.location.hash !== "#mood-tracking") return;
    setMarkSetting(true);
    focusSwitch.current = true;
    setSettingsOpen(true);
  }, [settingLoaded]);
  // After the render that opened the fold: a focus asked for before it
  // opened went nowhere (the heading kept it).
  useEffect(() => {
    if (!settingsOpen || !focusSwitch.current) return;
    focusSwitch.current = false;
    const setting = document.getElementById("mood-tracking");
    setting?.scrollIntoView({ block: "center" });
    setting?.querySelector<HTMLElement>('[role="switch"]')?.focus();
  }, [settingsOpen]);

  const setMoodTracking = async (enabled: boolean) => {
    setSwitching(true);
    setNotice(null);
    try {
      const res = await api.setMoodTracking(enabled);
      qc.setQueryData<MemoryList>(keys.memories, (d) => d && { ...d, mood_tracking_enabled: res.mood_tracking_enabled });
      setAnnouncement(res.mood_tracking_enabled ? "Mood tracking is turned on." : "Mood tracking is turned off.");
    } catch {
      setNotice("We could not change the mood tracking setting. Please try again.");
    } finally {
      setSwitching(false);
    }
  };

  // "How often should I ask how you're doing?": the daily mood question and,
  // for caregivers, the check-in (CareMirror, Shi et al. 2026, §6.1.2, §7.3.1).
  const setCheckInFrequency = async (frequency: CheckInFrequency) => {
    setSavingFrequency(true);
    setNotice(null);
    try {
      const res = await api.setCheckInFrequency(frequency);
      const saved = res.check_in_frequency ?? frequency;
      qc.setQueryData<MemoryList>(keys.memories, (d) => d && { ...d, check_in_frequency: saved });
      rememberCheckInFrequency(saved);
      const label = CHECK_IN_FREQUENCY_OPTIONS.find((o) => o.value === saved)?.label ?? saved;
      setAnnouncement(`I’ll ask: ${label.toLowerCase()}.`);
    } catch {
      setNotice("We could not change how often I ask. Please try again.");
    } finally {
      setSavingFrequency(false);
    }
  };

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

  const forgetCheckIn = async (checkIn: MoodCheckIn) => {
    setBusy(checkIn.id);
    setNotice(null);
    try {
      await api.forgetCheckIn(checkIn.id);
      qc.setQueryData<MoodCheckIn[]>(keys.checkIns, (list) => list?.filter((c) => c.id !== checkIn.id));
      setAnnouncement("Forgot that check-in.");
    } catch {
      setNotice("We could not forget that check-in. Please try again.");
    } finally {
      setBusy(null);
    }
  };

  const now = new Date();
  const entries = history.data?.entries ?? [];
  const checkInList = checkIns.data ?? [];
  // For the strip, the calendar and the "hard stretch" note: every mood the
  // user chose or I noted, check-ins included. The list by conversation
  // below keeps to conversations.
  const allMoods = [...entries, ...checkInEntries(checkInList)];
  const shown = goodOnly ? entries.filter(isGoodMoment) : entries;
  // One row per conversation per day, grouped under the day.
  const byDay: { day: string; rows: ConversationMood[] }[] = [];
  for (const row of conversationMoods(shown)) {
    const last = byDay.at(-1);
    if (last?.day === row.day) last.rows.push(row);
    else byDay.push({ day: row.day, rows: [row] });
  }
  const days = dailyMoods(allMoods, 14, now);
  const thisMonth = monthCalendar(allMoods, now.getFullYear(), now.getMonth(), now);
  const lastMonthStart = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const lastMonth = monthCalendar(allMoods, lastMonthStart.getFullYear(), lastMonthStart.getMonth(), now);
  const noted = (weeks: ReturnType<typeof monthCalendar>) => weeks.flat().filter((d) => d?.group).length;
  // The strip needs a few marked days to say anything (it was mostly dots); a
  // calendar reads fine with blanks, so a month is offered from its first marked day.
  const views: Record<View, boolean> = {
    weeks: stripWorthShowing(days),
    month: noted(thisMonth) > 0,
    lastMonth: noted(lastMonth) > 0,
  };
  const view: View | undefined = chosenView ?? (["weeks", "month", "lastMonth"] as const).find((v) => views[v]);
  const VIEW_LABEL: Record<View, string> = { weeks: "Two weeks", month: "This month", lastMonth: "Last month" };
  const monthHeading =
    view === "lastMonth" ? MONTH_NAME.format(lastMonthStart) : `${MONTH_NAME.format(now)} so far`;
  // "So far": weeks of this month that are all still to come are left out.
  const shownMonth =
    view === "lastMonth" ? lastMonth : thisMonth.filter((week) => week.some((d) => d && !d.future));

  /** A marked day in the strip or calendar opens that day in the list below and moves there. */
  const showDay = (day: string) => {
    if (goodOnly && !shown.some((e) => localDay(new Date(e.created_at)) === day)) setGoodOnly(false);
    setOpenDays((o) => ({ ...o, [day]: true }));
    // After React has drawn the opened day. A day with only check-ins goes
    // to its first check-in instead.
    setTimeout(() => {
      const group = document.getElementById(`mood-day-${day}`);
      if (group) {
        group.scrollIntoView({ block: "start" });
        group.querySelector("summary")?.focus();
        return;
      }
      const checkIn = document.getElementById(`check-in-day-${day}`);
      checkIn?.scrollIntoView({ block: "start" });
      checkIn?.focus();
    }, 0);
  };

  /**
   * One day's mark: a button to that day when something was noted, otherwise a blank.
   * In the calendar (``number`` given) the date is inside the mark, so a week is one row.
   */
  const dayMark = (d: DayMood, future = false, number?: number) => {
    const label = d.date.toLocaleDateString(APP_LOCALE, { weekday: "short", month: "short", day: "numeric" });
    const inCalendar = number !== undefined;
    const date = inCalendar && (
      <span className="mood-cal-num" aria-hidden="true">
        {number}
      </span>
    );
    if (d.group) {
      return (
        <button
          type="button"
          className={`mood-day mood-chip-${groupClass(d.group)}${inCalendar ? " mood-cal-day" : ""}`}
          aria-label={`${label}: ${DAY_WORD[d.group]}. Show this day.`}
          title={`${label}: ${DAY_WORD[d.group]}`}
          onClick={() => showDay(d.day)}
        >
          {date}
          <span aria-hidden="true">{GROUP_EMOJI[d.group]}</span>
        </button>
      );
    }
    const words = future ? "still to come" : "nothing noted";
    return (
      <span
        className={`mood-day mood-day-empty${future ? " mood-day-future" : ""}${inCalendar ? " mood-cal-day" : ""}`}
        role="img"
        aria-label={`${label}: ${words}`}
        title={`${label}: ${words}`}
      >
        {date}
      </span>
    );
  };

  // A key to the marks: each one kept whole on its line (a mark never apart from its word),
  // in a row under the strip and one per line beside a month. Under each word,
  // the Mood check-in's feelings marked that way ("Worried, Sad, Lonely").
  const legend = (
    <ul className="mood-legend" aria-label="What the marks mean">
      {(["okay", "tired", "low"] as const).map((g) => (
        <li key={g}>
          <span aria-hidden="true">{GROUP_EMOJI[g]}</span>
          <span className="mood-legend-word">
            {GROUP_WORD[g]}
            {feelingsIn(g) && <span className="mood-legend-feelings">{feelingsIn(g)}</span>}
          </span>
        </li>
      ))}
      <li>
        <span className="mood-legend-blank" aria-hidden="true" /> Nothing noted
      </li>
    </ul>
  );

  /** What the user wrote, and Change / Not right? / Forget this, for one message. */
  const entryActions = (entry: MoodEntry) => {
    const mood = shownMood(entry);
    if (!mood) return null;
    return (
      <>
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
            <button type="button" className="btn" onClick={() => setCorrecting(null)}>
              Cancel
            </button>
          </div>
        ) : (
          // Buttons as on Summaries and Reminders; each one names its entry for screen readers,
          // since every row has the same two.
          <div className="actions">
            <button
              type="button"
              className="btn"
              disabled={busy === entry.id}
              aria-label={`${mood.guess ? "Not right?" : "Change"} ${mood.word}, ${timeOf(entry.created_at)}`}
              onClick={() => setCorrecting(entry.id)}
            >
              {mood.guess ? "Not right?" : "Change"}
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy === entry.id}
              aria-label={`Forget ${mood.word}, ${timeOf(entry.created_at)}`}
              onClick={() => forget(entry)}
            >
              Forget this
            </button>
          </div>
        )}
      </>
    );
  };

  /** "my guess (sounded worried)" or "you chose". */
  const whose = (entry: MoodEntry) => {
    const mood = shownMood(entry);
    if (!mood) return "";
    return mood.guess ? `my guess${mood.sounded ? ` (sounded ${mood.sounded})` : ""}` : "you chose";
  };

  return (
    <>
      {/* The tabs are the band (as Chat's): the heading, the menu item's
          name, is for screen readers and where focus lands. */}
      <header className="panel-header section-band">
        <h2 ref={heading} tabIndex={-1} className="sr-only">
          Check-in
        </h2>
        <WellbeingTabs current="mood" />
      </header>
      <LiveAnnouncer message={announcement} />

      {notice && (
        <p className="notice error" role="alert">
          {notice} <ReportProblem area="memories" />
        </p>
      )}

      <div className="messages mood-page">
        {/* Check-in's second tab; the mood check-in is the first. */}
        {/* Short: each box below says what it holds and what you can do. */}
        <PageIntro text="How you’ve felt this month and last. Only you can see this." />


        {(history.isPending || checkIns.isPending) && <LoadingLine className="empty">Loading your mood…</LoadingLine>}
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

        {/* No moods yet: what will be here, and the one thing to do, in one
            card (it was a grey line floating mid-page, left to the Settings
            box below to fill the page). */}
        {history.data && checkIns.data && allMoods.length === 0 && (
          <section className="memory-group memory-group-mood mood-empty" aria-labelledby="mood-empty-title">
            <div className="memory-group-title">
              <span className="memory-group-icon" aria-hidden="true">
                <MenuIcon name="wellbeing" />
              </span>
              <div>
                <h3 id="mood-empty-title">No moods yet</h3>
                <p className="memory-group-sub">They appear here after you check in, or chat with me.</p>
              </div>
            </div>
            <div className="empty-card-body">
              <Link className="btn btn-primary" href={CHECK_IN_HREF}>
                Check in now
              </Link>
            </div>
          </section>
        )}

        {history.data && checkIns.data && allMoods.length > 0 && (
          <>
            {/* A worrying pattern gets a next step, never a verdict (CareMirror, §6.1.3, §6.2.2). */}
            {hardStretch(allMoods, now) && (
              <div className="notice mood-next-step" role="note">
                <p>
                  The last few days have looked hard. It can help to talk with someone you trust, or to{" "}
                  <Link href="/chat/groups">find a group</Link> of people in a similar situation.
                </p>
              </div>
            )}

            {/* Once a day has a mood: a month calendar first, the strip from a few marked days. */}
            {view && (
            <section aria-labelledby="mood-days-title" className="memory-group memory-group-mood">
              <div className="section-head mood-box-head">
                <div className="memory-group-title">
                  <span className="memory-group-icon" aria-hidden="true">
                    <MenuIcon name="calendar" />
                  </span>
                  <div>
                    <h3 id="mood-days-title">{view === "weeks" ? "The last two weeks" : monthHeading}</h3>
                    <p className="memory-group-sub">One mark for each day. Choose a day to see it below.</p>
                  </div>
                </div>
                {/* Only the views with something in them; one alone needs no switch. */}
                {Object.values(views).filter(Boolean).length > 1 && (
                  <div className="mood-filter" role="group" aria-label="Show">
                    {(["weeks", "month", "lastMonth"] as const)
                      .filter((v) => views[v])
                      .map((v) => (
                        <button
                          key={v}
                          type="button"
                          className="btn"
                          aria-pressed={view === v}
                          onClick={() => setChosenView(v)}
                        >
                          {VIEW_LABEL[v]}
                        </button>
                      ))}
                  </div>
                )}
              </div>
              {view === "weeks" ? (
                <ol className="mood-days">
                  {days.map((d) => (
                    <li key={d.day} className="mood-day-item">
                      {dayMark(d)}
                      <span className="mood-day-label" aria-hidden="true">
                        {d.date.toLocaleDateString(APP_LOCALE, { weekday: "narrow" })}
                      </span>
                    </li>
                  ))}
                </ol>
              ) : (
                // The sentence and legend beside the calendar where there is room, under it on a phone.
                <div className="mood-month-layout">
                  <div className="mood-month-side">
                    {/* A plain sentence first: what the calendar shows, in words. */}
                    <p className="mood-month-sentence">
                      {monthSentence(shownMonth.flat().filter((d) => d !== null))}
                    </p>
                    {legend}
                  </div>
                  <div className="mood-month-cal">
                  <table className="mood-month" aria-labelledby="mood-days-title">
                    <thead>
                      <tr>
                        {WEEKDAYS.map((w) => (
                          <th key={w.long} scope="col" abbr={w.long}>
                            {/* "Su Mo Tu" where "Sun Mon Tue" do not fit
                                (a narrow phone at large text ran them together). */}
                            <span className="weekday-short">{w.short}</span>
                            <span className="weekday-tiny" aria-hidden="true">
                              {w.short.slice(0, 2)}
                            </span>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {shownMonth.map((week, i) => (
                        <tr key={i}>
                          {week.map((d, j) => (
                            <td key={d?.day ?? `blank-${j}`}>{d && dayMark(d, d.future, d.date.getDate())}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  </div>
                </div>
              )}
              {view === "weeks" && legend}
            </section>
            )}

            {checkInList.length > 0 && (
              <section aria-labelledby="check-in-list-title" className="memory-group memory-group-mood">
                <div className="memory-group-title">
                  <span className="memory-group-icon" aria-hidden="true">
                    <MenuIcon name="wellbeing" />
                  </span>
                  <div>
                    <h3 id="check-in-list-title">Your mood check-ins</h3>
                    <p className="memory-group-sub">Newest first. Forget any of them.</p>
                  </div>
                </div>
                <ul className="mood-entries check-in-list">
                  {checkInList.map((checkIn, index) => {
                    const f = feelingOf(checkIn.feeling);
                    const day = localDay(new Date(checkIn.created_at));
                    const firstOfDay = index === 0 || localDay(new Date(checkInList[index - 1].created_at)) !== day;
                    const when = `${dayHeading(day, now)}, ${timeOf(checkIn.created_at)}`;
                    return (
                      <li
                        key={checkIn.id}
                        id={firstOfDay ? `check-in-day-${day}` : undefined}
                        tabIndex={firstOfDay ? -1 : undefined}
                        className="memory-row mood-entry"
                      >
                        <p className="mood-entry-meta">
                          <span aria-hidden="true">{f.emoji}</span> <strong>{f.label}</strong> · {when}
                        </p>
                        {checkIn.note && <p className="check-in-list-note">{checkIn.note}</p>}
                        <div className="actions">
                          <button
                            type="button"
                            className="btn"
                            disabled={busy === checkIn.id}
                            aria-label={`Forget ${f.label}, ${when}`}
                            onClick={() => forgetCheckIn(checkIn)}
                          >
                            Forget this
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}

            {entries.length > 0 && (
            <section aria-labelledby="mood-list-title" className="memory-group memory-group-mood">
              <div className="section-head">
                <div className="memory-group-title">
                  <span className="memory-group-icon" aria-hidden="true">
                    {/* The speech bubble also used for Send feedback: here, a conversation. */}
                    <MenuIcon name="feedback" />
                  </span>
                  <div>
                    <h3 id="mood-list-title">By conversation</h3>
                    <p className="memory-group-sub">Newest first. Correct or forget any of them.</p>
                  </div>
                </div>
                <div className="mood-filter" role="group" aria-label="Show">
                  <button type="button" className="btn" aria-pressed={!goodOnly} onClick={() => setGoodOnly(false)}>
                    All
                  </button>
                  <button type="button" className="btn" aria-pressed={goodOnly} onClick={() => setGoodOnly(true)}>
                    Good moments
                  </button>
                </div>
              </div>

              {shown.length === 0 && <p>No good moments noted this month or last month.</p>}

              {/* One line per day, only the newest open: a busy month stays a short list.
                  A day's conversations are one click away, and a mark above opens its day. */}
              {byDay.map(({ day, rows }, index) => {
                const dayMood = mainMood(rows.flatMap((r) => r.entries));
                return (
                <details
                  key={day}
                  id={`mood-day-${day}`}
                  className="mood-day-group"
                  open={openDays[day] ?? index === 0}
                  onToggle={(e) => {
                    const open = e.currentTarget.open;
                    setOpenDays((o) => (o[day] === open ? o : { ...o, [day]: open }));
                  }}
                >
                  <summary>
                    <MenuIcon name="chevron" className="toggle-chevron" />
                    <h4>{dayHeading(day, now)}</h4>
                    <span className="mood-day-summary">
                      {rows.length} {rows.length === 1 ? "conversation" : "conversations"}
                      {dayMood && (
                        <>
                          {" · "}
                          <span className={`mood-badge mood-chip-${groupClass(dayMood.group)}`}>
                            <span aria-hidden="true">{GROUP_EMOJI[dayMood.group]}</span> {DAY_WORD[dayMood.group]}
                          </span>
                        </>
                      )}
                    </span>
                  </summary>
                  <ul className="mood-entries">
                    {rows.map((row) => {
                      const single = row.entries.length === 1 ? row.entries[0] : null;
                      return (
                        <li key={row.key} className="memory-row mood-entry">
                          <div className="mood-entry-head">
                            <span className={`mood-badge mood-chip-${groupClass(row.mood.group)}`}>
                              <span aria-hidden="true">{GROUP_EMOJI[row.mood.group]}</span> {row.mood.word}
                            </span>
                            <span className="mood-entry-meta">
                              {single ? whose(single) : row.mood.guess ? "my guess" : "you chose"} ·{" "}
                              {timeOf(row.entries[0].created_at)} ·{" "}
                              <Link href={`/chat/${row.conversationId}`}>{row.title || "Conversation"}</Link>
                            </span>
                          </div>
                          {single ? (
                            entryActions(single)
                          ) : (
                            // Several messages: the conversation's mood first, each message one click away.
                            <details className="group-more mood-messages">
                              <summary className="toggle-pill">
                                See the {row.entries.length} messages
                                <MenuIcon name="chevron" className="toggle-chevron" />
                              </summary>
                              <ul className="mood-entries">
                                {row.entries.map((entry) => {
                                  const mood = shownMood(entry);
                                  if (!mood) return null;
                                  return (
                                    <li key={entry.id} className="memory-row mood-entry mood-message">
                                      <p className="mood-entry-meta">
                                        <span aria-hidden="true">{GROUP_EMOJI[mood.group]}</span> {mood.word} ·{" "}
                                        {whose(entry)} · {timeOf(entry.created_at)}
                                      </p>
                                      {entryActions(entry)}
                                    </li>
                                  );
                                })}
                              </ul>
                            </details>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </details>
                );
              })}
            </section>
            )}
          </>
        )}

        {/* Settings last: the page is about the moods, so they come first.
            #mood-tracking (a conversation's "Turn this off") still scrolls
            to the switch. */}
        {settings.data && (
          <section aria-labelledby="mood-settings-title" className="memory-group memory-group-mood mood-settings">
            <div className="memory-group-title">
              <span className="memory-group-icon" aria-hidden="true">
                <MenuIcon name="gear" />
              </span>
              <div>
                <h3 id="mood-settings-title">Mood settings</h3>
                <p className="memory-group-sub">{settingsSummary(settings.data)}</p>
              </div>
            </div>
            {/* Folded: changed now and then, and the page is about the moods.
                Opened by #mood-tracking (a conversation's "Turn this off"). */}
            <details
              className="group-more mood-settings-more"
              open={settingsOpen}
              onToggle={(e) => setSettingsOpen(e.currentTarget.open)}
            >
              <summary className="toggle-pill">
                {settingsOpen ? "Hide mood settings" : "Show mood settings"}
                <MenuIcon name="chevron" className="toggle-chevron" />
              </summary>
              <div
                className={`keep-setting mood-tracking-setting${markSetting ? " is-target" : ""}`}
                id="mood-tracking"
              >
                <div className="keep-setting-head">
                  <h4 id="mood-setting-title">Mood tracking</h4>
                  <Switch
                    checked={settings.data.mood_tracking_enabled}
                    onChange={setMoodTracking}
                    labelledBy="mood-setting-title"
                    describedBy="mood-setting-text"
                    disabled={switching}
                  />
                </div>
                <p id="mood-setting-text">
                  {settings.data.mood_tracking_enabled
                    ? "I notice how you seem in saved conversations, and may gently check in if you’ve seemed low for a while. When you ask how you’ve been, I use the moods you chose. Never in private sessions."
                    : "Off: I won’t note how you feel, and earlier notes and check-ins aren’t used. Turn it on to see new moods here."}
                </p>
                <p className="keep-mood-hint">Check-ins and questionnaires are kept either way.</p>
              </div>
              <fieldset className="check-in-frequency-setting" id="check-in-frequency">
                <legend>
                  <h4>How often should I ask how you’re doing?</h4>
                </legend>
                <div className="choice-list choice-list-compact">
                  {CHECK_IN_FREQUENCY_OPTIONS.map((option) => (
                    <label key={option.value} className="choice">
                      <input
                        type="radio"
                        name="check-in-frequency"
                        value={option.value}
                        checked={(settings.data.check_in_frequency ?? "daily") === option.value}
                        disabled={savingFrequency}
                        onChange={() => setCheckInFrequency(option.value)}
                      />
                      <span className="choice-label">{option.label}</span>
                      <span className="choice-description">{option.description}</span>
                    </label>
                  ))}
                </div>
                {caregiver && (
                  <p className="keep-mood-hint">
                    This also sets how often I ask how you’re holding up when we talk about the person you care for.
                  </p>
                )}
                {!settings.data.mood_tracking_enabled && (
                  <p className="keep-mood-hint">Mood tracking is off, so the daily question isn’t asked.</p>
                )}
              </fieldset>
            </details>
          </section>
        )}
      </div>
    </>
  );
}
