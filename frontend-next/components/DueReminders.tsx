"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useAccessibilityValues } from "@/hooks/useAccessibility";
import { api } from "@/lib/api";
import { CHECK_IN_HREF } from "@/lib/appNav";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import { canNotify, formatTimeOfDay, reminderAnnouncement } from "@/lib/reminders";
import { profileVoiceLanguage } from "@/lib/speech";
import type { DueReminder } from "@/lib/types";
import { LiveAnnouncer } from "./LiveAnnouncer";

const SPEECH_RATES: Record<string, number> = { slow: 0.85, normal: 1, fast: 1.15 };

/**
 * The reminder card: whatever reminder is due, large, with Done / Snooze /
 * Skip. Polled every minute. Each reminder is announced (spoken, if spoken
 * replies are on; a browser notification, if the user opted in) once, and
 * once more for its single gentle follow-up; the server then stops.
 *
 * ``showIn``: draw the card there instead (the phone's conversation list,
 * where the page it normally sits in is hidden). A portal, not a second
 * instance, so the card keeps what it has already announced.
 */
export function DueReminders({ showIn = null }: { showIn?: HTMLElement | null }) {
  const qc = useQueryClient();
  const due = useQuery({
    queryKey: keys.dueReminders,
    queryFn: async () => (await api.dueReminders()).due,
    refetchInterval: 60_000,
    // Keeps checking in a background tab, so a notification can be shown.
    refetchIntervalInBackground: true,
    staleTime: 30_000,
  });
  const accessibility = useAccessibilityValues();
  const announced = useRef(new Set<string>());
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const current: DueReminder | undefined = due.data?.[0];
  const profile = useQuery(pageQueries.profile);

  useEffect(() => {
    if (!current) return;
    const id = `${current.delivery_id}:${current.follow_up ? 1 : 0}`;
    if (announced.current.has(id)) return;
    announced.current.add(id);
    const text = reminderAnnouncement(current.title, current.follow_up);
    if (accessibility.data?.spoken_responses_enabled === true && "speechSynthesis" in window) {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.rate = SPEECH_RATES[accessibility.data.speech_rate ?? "slow"] ?? 0.85;
      // In the voice of the language on About you, as replies are read.
      utterance.lang = profileVoiceLanguage(profile.data?.values?.language);
      window.speechSynthesis.speak(utterance);
    }
    if (canNotify() && document.visibilityState !== "visible") {
      try {
        // Same tag: a follow-up replaces the first notification, never stacks.
        new Notification("Reminder", { body: current.title, tag: current.delivery_id });
      } catch {
        // Some browsers only allow notifications from a service worker.
      }
    }
  }, [current, accessibility.data, profile.data]);

  if (!current) return status ? <LiveAnnouncer message={status} /> : null;

  const answer = async (action: "done" | "snooze" | "skip") => {
    setBusy(true);
    setError(null);
    try {
      await api.answerReminder(current.delivery_id, action, 10);
      setStatus(
        action === "done"
          ? `Marked as done: ${current.title}.`
          : action === "snooze"
            ? "I’ll remind you again in 10 minutes."
            : "Skipped this time.",
      );
      qc.setQueryData<DueReminder[]>(keys.dueReminders, (list = []) =>
        list.filter((d) => d.delivery_id !== current.delivery_id),
      );
      qc.invalidateQueries({ queryKey: keys.reminders });
    } catch {
      setError("I couldn’t save that. Please try again.");
      // Answered elsewhere (another tab) or closed: show what is due now.
      qc.invalidateQueries({ queryKey: keys.dueReminders });
    } finally {
      setBusy(false);
    }
  };

  const headingId = `reminder-${current.delivery_id}`;
  const card = (
    <section className="reminder-card" aria-labelledby={headingId}>
      <p className="reminder-card-label">
        {current.follow_up ? "Just checking in" : "Reminder"} · {formatTimeOfDay(current.time_of_day)}
      </p>
      <h2 id={headingId} className="reminder-card-title">
        {current.title}
      </h2>
      {current.notes && <p className="reminder-card-notes">{current.notes}</p>}
      <div className="reminder-card-actions">
        <button className="btn btn-primary" disabled={busy} onClick={() => answer("done")}>
          Done
        </button>
        <button className="btn" disabled={busy} onClick={() => answer("snooze")}>
          Snooze 10&nbsp;min
        </button>
        <button className="btn" disabled={busy} onClick={() => answer("skip")}>
          Skip
        </button>
        {current.kind === "check_in" && (
          // Opening the Mood check-in is doing it: it counts as Done, so the
          // card goes away instead of asking again above the check-in.
          <Link className="btn" href={CHECK_IN_HREF} onClick={() => void answer("done")}>
            Check in now
          </Link>
        )}
      </div>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      <LiveAnnouncer message={status || reminderAnnouncement(current.title, current.follow_up)} />
    </section>
  );
  return showIn ? createPortal(card, showIn) : card;
}
