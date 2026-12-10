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
  describeSchedule,
  KIND_LABELS,
  notificationsWanted,
  setNotificationsWanted,
} from "@/lib/reminders";
import type { Reminder } from "@/lib/types";
import { ReportProblem } from "@/components/ReportProblem";
import { ReminderForm } from "@/components/ReminderForm";
import { focusSoon, headingNear } from "@/lib/focus";

// Saved as the reminder's title, as backend/reminders/models.py CHECK_IN_TITLE.
const CHECK_IN_TITLE = "Mood check-in";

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
      return true;
    } catch (e) {
      setNotice(e instanceof ApiError && e.message ? e.message : failed);
      return false;
    }
  };

  return (
    <>
      <header className="panel-header">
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
              onChange={async (fn, done) => {
                await act(fn, done, "We could not change the mood check-in reminder. Please try again.");
              }}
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
                      onDelete={() => {
                        // The row goes, and its buttons with it: to "Your reminders".
                        const back = headingNear(document.activeElement);
                        act(
                          () => api.deleteReminder(r.id),
                          `Deleted: ${r.title}.`,
                          "We could not delete this reminder. Please try again.",
                        ).then((ok) => ok && focusSoon(back));
                      }}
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

/** The opt-in daily reminder to do the Mood check-in, at a time the user picks. */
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
      checked ? "Mood check-in reminder is turned on." : "Mood check-in reminder is turned off.",
    );

  return (
    <section className="memory-group memory-group-keep keep-settings" aria-labelledby="check-in-title">
      <div className="keep-setting">
        <div className="keep-setting-head">
          <div className="memory-group-title">
            <span className="memory-group-icon" aria-hidden="true">
              {/* The Check-in menu item's heart: a reminder to check in. */}
              <MenuIcon name="wellbeing" />
            </span>
            {/* A non-breaking hyphen: beside the switch on a phone, "check-" / "in" split. */}
            <h3 id="check-in-title">{"Mood check\u2011in reminder"}</h3>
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
            ? "Once a day I’ll gently remind you to say how you’re feeling. If you don’t answer, I won’t keep asking."
            : "Turn it on for a gentle reminder each day to say how you’re feeling, at a time you choose."}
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
                  "Reminder time changed.",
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
