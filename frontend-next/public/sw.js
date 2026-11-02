/*
 * PersonaBot service worker: shows due reminders pushed by the backend
 * (backend/reminders/push.py) while the app is closed or in the background.
 * Registered from lib/push.ts. It caches nothing; the app works as before.
 */

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { body: event.data ? event.data.text() : "" };
  }
  event.waitUntil(show(data));
});

async function show(data) {
  // An open app shows the reminder card now instead of at its next check.
  const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  for (const w of windows) w.postMessage({ type: "reminder-due" });
  // Always shown: Chrome requires a notification for every push.
  await self.registration.showNotification(data.title || "Reminder", {
    body: data.body || "",
    // Same tag: the follow-up replaces the first notification, never stacks.
    tag: data.tag || "reminder",
    renotify: true,
    requireInteraction: true,
    data: { url: data.url || "/chat" },
  });
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL((event.notification.data && event.notification.data.url) || "/chat", self.location.origin);
  event.waitUntil(openApp(url.href));
});

async function openApp(url) {
  const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  // Any open PersonaBot tab: bring it forward (the card is on every page).
  const existing = windows.find((w) => new URL(w.url).origin === self.location.origin);
  if (existing) {
    await existing.focus();
    existing.postMessage({ type: "reminder-due" });
    return;
  }
  await self.clients.openWindow(url);
}

// The browser replaced the subscription (keys rotated, expired): save the
// new one, as the Reminders page switch does.
self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil(resubscribe(event));
});

async function resubscribe(event) {
  const old = event.oldSubscription;
  const options = old ? old.options : null;
  if (!options || !options.applicationServerKey) return;
  const subscription = event.newSubscription || (await self.registration.pushManager.subscribe(options));
  await fetch("/api/users/me/push/subscription", {
    method: "PUT",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "x-pb-client": "1" },
    body: JSON.stringify(subscription.toJSON()),
  });
}
