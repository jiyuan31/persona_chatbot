"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { LoadingLine } from "@/components/LoadingLine";
import { MenuIcon } from "@/components/MenuIcons";
import { ReportProblem } from "@/components/ReportProblem";
import { WellbeingTabs } from "@/components/WellbeingTabs";
import { api } from "@/lib/api";
import { CHECK_IN_MOOD_OPTIONS } from "@/lib/caregiving";
import { feelingOf, FEELINGS, NOTE_LENGTH, todaysAnswer } from "@/lib/checkIn";
import { APP_LOCALE } from "@/lib/dates";
import { localDay, markMoodGreetingShown } from "@/lib/moodGreeting";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { CheckInFeeling, MoodCheckIn, MoodEntry } from "@/lib/types";
import { dueCount, MOOD_HREF, WELLBEING_HREF } from "@/lib/wellbeing";

const TIME = new Intl.DateTimeFormat(APP_LOCALE, { hour: "numeric", minute: "2-digit", hour12: true });

/**
 * Mood check-in: the first page after logging in. Pick the feeling closest
 * to how you are (six, the good ones first), add a note if you like, save.
 * Once checked in today, here or by answering "How are you doing today?" in
 * Chat, the page shows that answer, with ways on: talk about it, see the
 * mood over time, or check in again.
 */
export default function CheckInPage() {
  const qc = useQueryClient();
  const checkIns = useQuery(pageQueries.checkIns);
  const moodToday = useQuery(pageQueries.moodToday);
  const wellbeing = useQuery(pageQueries.wellbeing);
  const heading = useRef<HTMLHeadingElement>(null);
  const [announcement, setAnnouncement] = useState("");
  // "Check in again": the form, even though there is a check-in today.
  const [again, setAgain] = useState(false);

  useEffect(() => heading.current?.focus(), []);

  // Wait for both: deciding on the check-ins alone would show the form for a
  // moment before a mood answered in Chat today replaced it. If the moods
  // from conversations fail to load, the check-ins alone decide.
  const ready = checkIns.data !== undefined && !moodToday.isPending;
  const today =
    ready && checkIns.data ? todaysAnswer(checkIns.data, moodToday.data ?? [], localDay(new Date()), localDay) : null;
  const showForm = ready && (!today || again);
  const due = wellbeing.data ? dueCount(wellbeing.data.questionnaires) : 0;

  // A check-in today, just saved or saved on another device, is today's
  // answer: the chat then doesn't ask "How are you doing today?" as well
  // (lib/moodGreeting.ts), as when it is answered or skipped there.
  useEffect(() => {
    if (today) markMoodGreetingShown();
  }, [today]);

  const saved = (checkIn: MoodCheckIn) => {
    qc.setQueryData<MoodCheckIn[]>(keys.checkIns, (list) => [checkIn, ...(list ?? [])]);
    setAgain(false);
    setAnnouncement(`Saved. You are feeling ${feelingOf(checkIn.feeling).label.toLowerCase()}.`);
  };

  return (
    <>
      {/* The tabs are the band (as Chat's): the heading, the menu item's
          name, is for screen readers and where focus lands. */}
      <header className="panel-header section-band">
        <h2 ref={heading} tabIndex={-1} className="sr-only">
          Check-in
        </h2>
        <WellbeingTabs current="check-in" />
      </header>
      <LiveAnnouncer message={announcement} />

      <div className="messages mood-page check-in-page">
        {(checkIns.isPending || moodToday.isPending) && !checkIns.isError && (
          <LoadingLine className="empty">Loading…</LoadingLine>
        )}
        {checkIns.isError && (
          <div className="empty" role="alert">
            <p>
              We could not load your check-ins. <ReportProblem area="memories" />
            </p>
            <button className="btn btn-primary" onClick={() => checkIns.refetch()}>
              Try again
            </button>
          </div>
        )}

        {showForm && <CheckInForm onSaved={saved} onCancel={today ? () => setAgain(false) : undefined} />}
        {!showForm && today?.kind === "check-in" && (
          <TodayCard checkIn={today.checkIn} onAgain={() => setAgain(true)} />
        )}
        {!showForm && today?.kind === "chat" && <ChatAnswerCard entry={today.entry} onAgain={() => setAgain(true)} />}

        {due > 0 && (
          <Link href={WELLBEING_HREF} className="check-in-more">
            <span className="check-in-more-text">
              <strong>{due === 1 ? "A short questionnaire is ready" : `${due} short questionnaires are ready`}</strong>
              <span>A few questions about how you have been lately. Only you can see your answers.</span>
            </span>
            <MenuIcon name="forward" />
          </Link>
        )}
      </div>
    </>
  );
}

function CheckInForm({ onSaved, onCancel }: { onSaved: (c: MoodCheckIn) => void; onCancel?: () => void }) {
  const [feeling, setFeeling] = useState<CheckInFeeling | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const firstChoice = useRef<HTMLInputElement>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaveError(null);
    // The button is never greyed out: pressing it says what is missing.
    if (!feeling) {
      setError("Please choose how you feel first.");
      firstChoice.current?.focus();
      return;
    }
    setSaving(true);
    try {
      onSaved(await api.saveCheckIn(feeling, note));
    } catch {
      setSaveError("We could not save your check-in. Please try again.");
      setSaving(false);
    }
  };

  return (
    <form className="memory-group check-in-card" onSubmit={submit} noValidate>
      <fieldset className="check-in-feelings" aria-describedby={error ? "check-in-error" : undefined}>
        <legend>How are you feeling today?</legend>
        <p className="hint">Choose the one closest to how you feel.</p>
        <div className="feeling-grid">
          {FEELINGS.map((f, index) => (
            <label key={f.value} className={`feeling-choice${feeling === f.value ? " is-checked" : ""}`}>
              <input
                ref={index === 0 ? firstChoice : undefined}
                type="radio"
                name="feeling"
                value={f.value}
                checked={feeling === f.value}
                onChange={() => {
                  setFeeling(f.value);
                  setError(null);
                }}
              />
              <span className="feeling-emoji" aria-hidden="true">
                {f.emoji}
              </span>
              <span className="feeling-label">{f.label}</span>
            </label>
          ))}
        </div>
        {error && (
          <p id="check-in-error" className="field-error">
            {error}
          </p>
        )}
      </fieldset>

      <div className="check-in-note">
        {/* One line above the box, so Save is on screen without scrolling. */}
        <label htmlFor="check-in-note" className="question">
          Anything you’d like to add? <span className="optional">(optional, only you can see it)</span>
        </label>
        <textarea
          id="check-in-note"
          className="text-input"
          rows={2}
          maxLength={NOTE_LENGTH}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>

      {saveError && (
        <p className="notice error" role="alert">
          {saveError}
        </p>
      )}
      <div className="check-in-actions">
        <button type="submit" className="btn btn-primary" disabled={saving}>
          {saving ? "Saving…" : "Save check-in"}
        </button>
        {onCancel && (
          <button type="button" className="btn" disabled={saving} onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}

function TodayCard({ checkIn, onAgain }: { checkIn: MoodCheckIn; onAgain: () => void }) {
  const f = feelingOf(checkIn.feeling);
  return (
    <TodayView
      emoji={f.emoji}
      title={`Today you’re feeling ${f.label.toLowerCase()}`}
      when={`Checked in at ${TIME.format(new Date(checkIn.created_at))}. Thank you.`}
      note={checkIn.note}
      hard={f.mood === "struggling"}
      talkHref="/chat/new"
      talkLabel="Talk about it in Chat"
      onAgain={onAgain}
    />
  );
}

/**
 * Today's mood answered in Chat ("How are you doing today?"), in its own
 * words: Chat's three answers are not the page's six feelings, so
 * "Struggling" stays "struggling" rather than a guess at Worried, Sad or
 * Lonely. "Check in again" adds a check-in here, which then shows instead.
 */
function ChatAnswerCard({ entry, onAgain }: { entry: MoodEntry; onAgain: () => void }) {
  const option = CHECK_IN_MOOD_OPTIONS.find((o) => o.mood === entry.chosen) ?? CHECK_IN_MOOD_OPTIONS[0];
  return (
    <TodayView
      emoji={option.emoji}
      title={`Today you told me you’re ${option.label.toLowerCase()}`}
      when={`Answered in Chat at ${TIME.format(new Date(entry.created_at))}. Thank you.`}
      note={null}
      hard={entry.chosen === "struggling"}
      talkHref={`/chat/${entry.conversation_id}`}
      talkLabel="Back to the conversation"
      onAgain={onAgain}
    />
  );
}

function TodayView({
  emoji,
  title: heading,
  when,
  note,
  hard,
  talkHref,
  talkLabel,
  onAgain,
}: {
  emoji: string;
  title: string;
  when: string;
  note: string | null;
  hard: boolean;
  talkHref: string;
  talkLabel: string;
  onAgain: () => void;
}) {
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus(), []);
  return (
    <section className="memory-group check-in-card check-in-today" aria-labelledby="check-in-today-title">
      <div className="check-in-today-head">
        <span className="check-in-today-emoji" aria-hidden="true">
          {emoji}
        </span>
        <div>
          <h3 id="check-in-today-title" ref={title} tabIndex={-1}>
            {heading}
          </h3>
          <p className="memory-group-sub">{when}</p>
        </div>
      </div>
      {note && <blockquote className="check-in-today-note">{note}</blockquote>}
      <p>
        {hard
          ? "I’m sorry it’s a hard day. If you’d like to talk about it, I’m here to listen."
          : "Would you like to tell me about it?"}
      </p>
      <div className="check-in-actions">
        <Link href={talkHref} className="btn btn-primary btn-with-icon">
          <MenuIcon name="assistant" />
          {talkLabel}
        </Link>
        <Link href={MOOD_HREF} className="btn btn-with-icon">
          <MenuIcon name="wellbeing" />
          See your mood over time
        </Link>
      </div>
      <p className="check-in-again">
        Feeling different now?{" "}
        <button type="button" className="btn-link" onClick={onAgain}>
          Check in again
        </button>
      </p>
    </section>
  );
}
