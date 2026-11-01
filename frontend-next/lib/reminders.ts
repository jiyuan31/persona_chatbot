import type { ReminderKind, ReminderProposal, ReminderRepeat } from "./types";

/** The browser's IANA time zone ("America/New_York"); reminders keep local time. */
export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export const KIND_LABELS: Record<ReminderKind, string> = {
  medication: "Medicine",
  appointment: "Appointment",
  activity: "Activity",
  check_in: "Daily check-in",
  custom: "Something else",
};

/** 0 = Monday, as in the backend. */
export const DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

// The app's own language, not the phone's: a phone set to Chinese otherwise
// shows "下午2:14" inside English sentences ("Every day at 下午2:14").
const APP_LOCALE = "en";

/** "08:00" → "8:00 AM". */
export function formatTimeOfDay(timeOfDay: string): string {
  const [hours, minutes] = timeOfDay.split(":").map(Number);
  const d = new Date(2000, 0, 1, hours, minutes);
  return d.toLocaleTimeString(APP_LOCALE, { hour: "numeric", minute: "2-digit" });
}

/** "Every day at 8:00 AM", "Mondays and Thursdays at 2:30 PM", "On Thu, Nov 5 at 9:00 AM". */
export function describeSchedule(r: {
  repeat: ReminderRepeat;
  days_of_week: number[];
  time_of_day: string;
  start_date: string;
}): string {
  const at = `at ${formatTimeOfDay(r.time_of_day)}`;
  if (r.repeat === "daily") return `Every day ${at}`;
  if (r.repeat === "weekly") {
    const names = r.days_of_week.map((d) => `${DAY_NAMES[d]}s`);
    const joined = names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
    return `${joined} ${at}`;
  }
  const [y, m, d] = r.start_date.split("-").map(Number);
  const day = new Date(y, m - 1, d).toLocaleDateString(APP_LOCALE, { weekday: "short", month: "short", day: "numeric" });
  return `On ${day} ${at}`;
}

/** The wording on the reminder card and what is spoken aloud. Never more than the user's own words. */
export function reminderAnnouncement(title: string, followUp: boolean): string {
  return followUp ? `Just checking in: ${title}` : `Reminder: ${title}`;
}

export function proposalSummary(p: ReminderProposal): string {
  return `${p.title} — ${describeSchedule(p).toLowerCase()}`;
}

// Browser notifications are opt-in on the Reminders page; the choice is kept
// in this browser only (it is a per-device permission anyway).
const NOTIFY_KEY = "pb-reminder-notifications";

export function notificationsWanted(): boolean {
  try {
    return localStorage.getItem(NOTIFY_KEY) === "on";
  } catch {
    return false;
  }
}

export function setNotificationsWanted(on: boolean) {
  try {
    if (on) localStorage.setItem(NOTIFY_KEY, "on");
    else localStorage.removeItem(NOTIFY_KEY);
  } catch {
    // Private windows may block storage; notifications then stay off.
  }
}

export function canNotify(): boolean {
  return (
    typeof window !== "undefined" &&
    "Notification" in window &&
    Notification.permission === "granted" &&
    notificationsWanted()
  );
}
