"use client";

import { LoadingLine } from "@/components/LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { AccountHint } from "@/components/AccountHint";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { MenuIcon } from "@/components/MenuIcons";
import { Switch } from "@/components/Switch";
import { api, ApiError } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import {
  currentPushSubscription,
  notificationRefusedMessage,
  pushSupported,
  subscribeToPush,
  unsubscribeFromPush,
} from "@/lib/push";
import { keys } from "@/lib/queryKeys";
import {
  browserTimeZone,
  DAY_NAMES,
  describeSchedule,
  KIND_LABELS,
  notificationsWanted,
  setNotificationsWanted,
} from "@/lib/reminders";
import type { Reminder, ReminderInput, ReminderKind, ReminderRepeat } from "@/lib/types";
import { BackLink } from "@/components/BackLink";
import { ReportProblem } from "@/components/ReportProblem";

const CHECK_IN_TITLE = "Daily check-in";

/** Add, change, pause and delete reminders; the opt-in daily check-in; browser notifications. */
export default function RemindersPage() {
  const qc = useQueryClient();
  const reminders = useQuery(pageQueries.reminders);
  const heading = useRef<HTMLHeadingElement>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const [editing, setEditing] = useState<Reminder | "new" | null>(null);
  const [added, setAdded] = useState(false);

  useEffect(() => heading.current?.focus(), []);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: keys.reminders });
  };

  const checkIn = reminders.data?.find((r) => r.kind === "check_in" && r.status !== "done");
  const others = reminders.data?.filter((r) => r !== checkIn) ?? [];

  const act = async (fn: () => Promise<unknown>, done: string, failed: string) => {
    setNotice(null);
    try {
      await fn();
      setAnnouncement(done);
      refresh();
    } catch (e) {
      setNotice(e instanceof ApiError && e.message ? e.message : failed);
    }
  };

  return (
    <>
      <header className="panel-header">
        <BackLink />
        <h2 ref={heading} tabIndex={-1}>
          Reminders
        </h2>
      </header>

      {notice && (
        <p className="notice error" role="alert">
          {notice} <ReportProblem area="reminders" />
        </p>
      )}

      <div className="messages memories reminders">
        {reminders.isPending && <LoadingLine className="empty">Loading your reminders…</LoadingLine>}
        {reminders.isError && (
          <div className="empty" role="alert">
            <p>We could not load your reminders. <ReportProblem area="reminders" /></p>
            <button className="btn btn-primary" onClick={() => reminders.refetch()}>
              Try again
            </button>
          </div>
        )}

        {reminders.data && (
          <>
            <CheckInSetting
              reminder={checkIn}
              onChange={(fn, done) => act(fn, done, "We could not change the daily check-in. Please try again.")}
            />

            {/* The Memories box style: the list in blue, the two settings in grey. */}
            <section aria-labelledby="reminder-list-title" className="memory-group memory-group-reminders">
              <div className="section-head">
                <div className="memory-group-title">
                  <span className="memory-group-icon" aria-hidden="true">
                    <MenuIcon name="reminders" />
                  </span>
                  <div>
                    <h3 id="reminder-list-title">Your reminders</h3>
                    <p className="memory-group-sub">Things to do, on your own schedule.</p>
                  </div>
                </div>
                <button className="btn btn-with-icon" onClick={() => setEditing("new")}>
                  <MenuIcon name="plus" />
                  Add a reminder
                </button>
              </div>
              <p>
                Reminders repeat your own schedule. For questions about medicines or doses, please ask your doctor or
                pharmacist. You can also ask me in a conversation, for example “Remind me to call Ann on Friday at 10”.
              </p>
              <AccountHint when={added} />
              {others.length === 0 ? (
                <p>You don’t have any reminders yet.</p>
              ) : (
                <ul className="memory-list reminder-list">
                  {others.map((r) => (
                    <ReminderRow
                      key={r.id}
                      reminder={r}
                      onEdit={() => setEditing(r)}
                      onPause={(paused) =>
                        act(
                          () => api.updateReminder(r.id, { status: paused ? "paused" : "active" }),
                          paused ? `Paused: ${r.title}.` : `Resumed: ${r.title}.`,
                          "We could not change this reminder. Please try again.",
                        )
                      }
                      onDelete={() =>
                        act(
                          () => api.deleteReminder(r.id),
                          `Deleted: ${r.title}.`,
                          "We could not delete this reminder. Please try again.",
                        )
                      }
                    />
                  ))}
                </ul>
              )}
            </section>

            <NotificationSetting />
          </>
        )}
      </div>

      {editing !== null && (
        <ReminderForm
          reminder={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(title, isNew) => {
            setEditing(null);
            setAnnouncement(isNew ? `Reminder added: ${title}.` : `Reminder updated: ${title}.`);
            if (isNew) setAdded(true);
            refresh();
          }}
        />
      )}

      <LiveAnnouncer message={announcement} />
    </>
  );
}

function ReminderRow({
  reminder: r,
  onEdit,
  onPause,
  onDelete,
}: {
  reminder: Reminder;
  onEdit: () => void;
  onPause: (paused: boolean) => void;
  onDelete: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const state = r.status === "paused" ? " · Paused" : r.status === "done" ? " · Done" : "";
  return (
    <li className="memory-row reminder-row">
      <p className="memory-value">{r.title}</p>
      <p className="reminder-schedule">
        {KIND_LABELS[r.kind]} · {describeSchedule(r)}
        {state}
      </p>
      {r.notes && <p>{r.notes}</p>}
      {confirming ? (
        <div className="actions" role="group" aria-label={`Delete ${r.title}?`}>
          <span>Delete this reminder?</span>
          <button className="btn btn-danger" onClick={onDelete}>
            Yes, delete
          </button>
          <button className="btn" onClick={() => setConfirming(false)} autoFocus>
            Keep it
          </button>
        </div>
      ) : (
        <div className="actions">
          <button className="btn" onClick={onEdit} aria-label={`Change ${r.title}`}>
            Change
          </button>
          {r.status !== "done" && (
            <button
              className="btn"
              onClick={() => onPause(r.status === "active")}
              aria-label={`${r.status === "active" ? "Pause" : "Resume"} ${r.title}`}
            >
              {r.status === "active" ? "Pause" : "Resume"}
            </button>
          )}
          <button className="btn" onClick={() => setConfirming(true)} aria-label={`Delete ${r.title}`}>
            Delete
          </button>
        </div>
      )}
    </li>
  );
}

/** The opt-in daily check-in: one daily reminder at a time the user picks. */
function CheckInSetting({
  reminder,
  onChange,
}: {
  reminder: Reminder | undefined;
  onChange: (fn: () => Promise<unknown>, done: string) => Promise<void>;
}) {
  const on = reminder !== undefined && reminder.status === "active";
  const [time, setTime] = useState(reminder?.time_of_day ?? "10:00");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (reminder) setTime(reminder.time_of_day);
  }, [reminder]);

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true);
    await onChange(fn, done);
    setBusy(false);
  };

  const toggle = (checked: boolean) =>
    run(
      () =>
        checked
          ? reminder
            ? api.updateReminder(reminder.id, { status: "active", time_of_day: time, timezone: browserTimeZone() })
            : api.createReminder({
                kind: "check_in",
                title: CHECK_IN_TITLE,
                repeat: "daily",
                days_of_week: [],
                time_of_day: time,
                timezone: browserTimeZone(),
              })
          : api.updateReminder(reminder!.id, { status: "paused" }),
      checked ? "Daily check-in is turned on." : "Daily check-in is turned off.",
    );

  return (
    <section className="memory-group memory-group-keep keep-settings" aria-labelledby="check-in-title">
      <div className="keep-setting">
        <div className="keep-setting-head">
          <div className="memory-group-title">
            <span className="memory-group-icon" aria-hidden="true">
              {/* A speech bubble: a reminder to chat. */}
              <MenuIcon name="feedback" />
            </span>
            {/* A non-breaking hyphen: beside the switch on a phone, "check-" / "in" split. */}
            <h3 id="check-in-title">{"Daily check\u2011in"}</h3>
          </div>
          <Switch
            checked={on}
            onChange={toggle}
            labelledBy="check-in-title"
            describedBy="check-in-text"
            disabled={busy}
          />
        </div>
        <p id="check-in-text">
          {on
            ? "Once a day I’ll show a gentle reminder to chat. If you don’t answer, I won’t keep asking."
            : "Off. Turn it on for a gentle reminder to chat once a day, at a time you choose."}
        </p>
        <div className="reminder-time-row">
          <label htmlFor="check-in-time">Time</label>
          <input
            id="check-in-time"
            type="time"
            className="text-input"
            value={time}
            onChange={(e) => setTime(e.target.value)}
          />
          {on && reminder && time !== reminder.time_of_day && (
            <button
              className="btn"
              disabled={busy || !time}
              onClick={() =>
                run(
                  () => api.updateReminder(reminder.id, { time_of_day: time, timezone: browserTimeZone() }),
                  "Check-in time changed.",
                )
              }
            >
              Save time
            </button>
          )}
        </div>
      </div>
    </section>
  );
}

/**
 * Notifications are off until the user turns them on here (and the browser
 * allows them). On a secure origin with push set up on the server, this
 * device is subscribed (public/sw.js), so reminders arrive even when the app
 * is closed; otherwise the browser notifies only while the page is open.
 */
function NotificationSetting() {
  const supported = typeof window !== "undefined" && "Notification" in window;
  const secure = typeof window !== "undefined" && window.isSecureContext;
  const [on, setOn] = useState(false);
  const [pushing, setPushing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  useEffect(() => {
    const wanted = supported && secure && Notification.permission === "granted" && notificationsWanted();
    setOn(wanted);
    if (wanted) currentPushSubscription().then((s) => setPushing(s !== null));
  }, [supported, secure]);

  const subscribe = async (): Promise<boolean> => {
    if (!pushSupported()) return false;
    try {
      const config = await api.pushConfig();
      if (!config.available || !config.public_key) return false;
      const subscription = await subscribeToPush(config.public_key);
      if (!subscription) return false;
      await api.savePushSubscription(subscription);
      return true;
    } catch {
      return false;
    }
  };

  const toggle = async (checked: boolean) => {
    setMessage(null);
    setBusy(true);
    try {
      if (!checked) {
        setNotificationsWanted(false);
        setOn(false);
        setPushing(false);
        const endpoint = await unsubscribeFromPush().catch((err) => {
          console.warn("Unsubscribing from push failed.", err);
          return null;
        });
        if (endpoint) {
          await api
            .deletePushSubscription(endpoint)
            .catch((err) => console.warn("Deleting the push subscription failed.", err));
        }
        return;
      }
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setMessage(notificationRefusedMessage(permission, navigator.userAgent));
        return;
      }
      setNotificationsWanted(true);
      setOn(true);
      const pushed = await subscribe();
      setPushing(pushed);
      if (!pushed && pushSupported()) {
        setMessage("Notifications could not be set up for when PersonaBot is closed. They still show while it is open.");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="memory-group memory-group-keep keep-settings" aria-labelledby="notify-title">
      <div className="keep-setting">
        <div className="keep-setting-head">
          <div className="memory-group-title">
            <span className="memory-group-icon" aria-hidden="true">
              <MenuIcon name="device" />
            </span>
            <h3 id="notify-title">Notifications on this device</h3>
          </div>
          <Switch
            checked={on}
            onChange={toggle}
            labelledBy="notify-title"
            describedBy="notify-text"
            disabled={!supported || !secure || busy}
          />
        </div>
        <p id="notify-text">
          {!supported
            ? "This browser cannot show notifications. Reminders still show here in the app."
            : !secure
              ? "Notifications need a secure (https) address for PersonaBot. Reminders still show here in the app."
              : on && pushing
                ? "Your device shows a notification for each reminder, even when PersonaBot is closed."
                : on
                  ? "When this page is open in the background, your browser shows a notification for each reminder."
                  : "Off. Reminders show here in the app while it is open."}
        </p>
        {message && <p role="status">{message}</p>}
      </div>
    </section>
  );
}

function ReminderForm({
  reminder,
  onClose,
  onSaved,
}: {
  reminder: Reminder | null;
  onClose: () => void;
  onSaved: (title: string, isNew: boolean) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [title, setTitle] = useState(reminder?.title ?? "");
  const [kind, setKind] = useState<ReminderKind>(reminder?.kind ?? "medication");
  const [repeat, setRepeat] = useState<ReminderRepeat>(reminder?.repeat ?? "daily");
  const [days, setDays] = useState<number[]>(reminder?.days_of_week ?? []);
  const [time, setTime] = useState(reminder?.time_of_day ?? "08:00");
  const [startDate, setStartDate] = useState(reminder?.start_date ?? "");
  const [notes, setNotes] = useState(reminder?.notes ?? "");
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
      timezone: browserTimeZone(),
    };
    setSaving(true);
    setError(null);
    try {
      if (reminder) await api.updateReminder(reminder.id, values);
      else await api.createReminder(values);
      onSaved(text, reminder === null);
    } catch (err) {
      setError((err as ApiError).message || "We could not save this reminder. Please try again.");
      setSaving(false);
    }
  };

  return (
    <dialog ref={dialog} className="add-memory reminder-form" aria-labelledby="reminder-form-title" onClose={onClose}>
      <h2 id="reminder-form-title">{reminder ? "Change reminder" : "Add a reminder"}</h2>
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
            .filter((k) => k !== "check_in" || reminder?.kind === "check_in")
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
            {saving ? "Saving…" : "Save reminder"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
