"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { browserTimeZone, DAY_NAMES, KIND_LABELS } from "@/lib/reminders";
import type { Reminder, ReminderInput, ReminderKind, ReminderRepeat } from "@/lib/types";

/**
 * Add or change a reminder (Reminders page), or correct one offered in chat
 * before setting it ("Edit" on the card): a misread time or date is fixed
 * here instead of being saved wrong or asked for all over again.
 */
export function ReminderForm({
  reminder,
  draft,
  proposalMessageId,
  onClose,
  onSaved,
}: {
  /** An existing reminder to change, or null to add one. */
  reminder: Reminder | null;
  /** A new reminder's starting values: one offered in chat, to correct before setting. */
  draft?: ReminderInput;
  /** With a draft: the chat reply that offered it, so saving also answers its card. */
  proposalMessageId?: string;
  onClose: () => void;
  onSaved: (title: string, isNew: boolean, saved: Reminder) => void;
}) {
  const start = reminder ?? draft;
  const dialog = useRef<HTMLDialogElement>(null);
  const [title, setTitle] = useState(start?.title ?? "");
  const [kind, setKind] = useState<ReminderKind>(start?.kind ?? "medication");
  const [repeat, setRepeat] = useState<ReminderRepeat>(start?.repeat ?? "daily");
  const [days, setDays] = useState<number[]>(start?.days_of_week ?? []);
  const [time, setTime] = useState(start?.time_of_day ?? "08:00");
  const [startDate, setStartDate] = useState(start?.start_date ?? "");
  const [notes, setNotes] = useState(start?.notes ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    // Not when already open: the effect runs twice in development, and
    // older Chrome (Android) throws on a second showModal(), crashing the page.
    if (dialog.current && !dialog.current.open) dialog.current.showModal();
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = title.trim();
    if (!text) return setError("Please write what you’d like to be reminded about.");
    if (!time) return setError("Please choose a time.");
    if (repeat === "weekly" && days.length === 0) return setError("Please choose at least one day.");
    if (repeat === "none" && !startDate) return setError("Please choose a date.");
    const values: ReminderInput = {
      kind,
      title: text,
      notes: notes.trim() || null,
      repeat,
      days_of_week: repeat === "weekly" ? days : [],
      time_of_day: time,
      start_date: startDate || null,
      timezone: draft?.timezone ?? browserTimeZone(),
    };
    setSaving(true);
    setError(null);
    try {
      const saved = reminder
        ? await api.updateReminder(reminder.id, values)
        : await api.createReminder(values, proposalMessageId);
      onSaved(text, reminder === null, saved);
    } catch (err) {
      setError((err as ApiError).message || "We could not save this reminder. Please try again.");
      setSaving(false);
    }
  };

  return (
    <dialog ref={dialog} className="add-memory reminder-form" aria-labelledby="reminder-form-title" onClose={onClose}>
      <h2 id="reminder-form-title">{reminder ? "Change reminder" : draft ? "Check this reminder" : "Add a reminder"}</h2>
      <form onSubmit={submit}>
        <label htmlFor="reminder-title">What to remind you about</label>
        <input
          id="reminder-title"
          className="text-input"
          value={title}
          maxLength={120}
          onChange={(e) => setTitle(e.target.value)}
          autoFocus
        />

        <label htmlFor="reminder-kind">Kind</label>
        <select
          id="reminder-kind"
          className="text-input"
          value={kind}
          onChange={(e) => setKind(e.target.value as ReminderKind)}
        >
          {/* The daily check-in has its own switch; only an older check-in
              made here before that still shows it as its kind. */}
          {(Object.keys(KIND_LABELS) as ReminderKind[])
            .filter((k) => k !== "check_in" || start?.kind === "check_in")
            .map((k) => (
            <option key={k} value={k}>
              {KIND_LABELS[k]}
            </option>
          ))}
        </select>

        <label htmlFor="reminder-repeat">How often</label>
        <select
          id="reminder-repeat"
          className="text-input"
          value={repeat}
          onChange={(e) => setRepeat(e.target.value as ReminderRepeat)}
        >
          <option value="none">Once</option>
          <option value="daily">Every day</option>
          <option value="weekly">On certain days each week</option>
        </select>

        {repeat === "weekly" && (
          <fieldset className="reminder-days">
            <legend>Days</legend>
            {DAY_NAMES.map((name, day) => (
              <label key={name} className="reminder-day">
                <input
                  type="checkbox"
                  checked={days.includes(day)}
                  onChange={(e) =>
                    setDays((list) => (e.target.checked ? [...list, day] : list.filter((d) => d !== day)))
                  }
                />
                {name}
              </label>
            ))}
          </fieldset>
        )}

        <label htmlFor="reminder-date">{repeat === "none" ? "Date" : "Starting on (optional)"}</label>
        <input
          id="reminder-date"
          type="date"
          className="text-input"
          value={startDate}
          onChange={(e) => setStartDate(e.target.value)}
        />

        <label htmlFor="reminder-time">Time</label>
        <input
          id="reminder-time"
          type="time"
          className="text-input"
          value={time}
          onChange={(e) => setTime(e.target.value)}
        />

        <label htmlFor="reminder-notes">Notes (optional)</label>
        <textarea
          id="reminder-notes"
          className="text-input"
          value={notes}
          maxLength={500}
          rows={2}
          onChange={(e) => setNotes(e.target.value)}
        />

        {error && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
        <div className="actions">
          <button type="button" className="btn" onClick={() => dialog.current?.close()}>
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? "Saving…" : draft ? "Set reminder" : "Save reminder"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
