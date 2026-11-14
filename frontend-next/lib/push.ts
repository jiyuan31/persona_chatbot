// Web Push for reminders: public/sw.js shows a due reminder while the app is
// closed. Needs a secure context (https or localhost); over plain
// http://<LAN IP> the browser has no service workers or push, and reminders
// show only in the app.

export const SERVICE_WORKER_URL = "/sw.js";

/** Whether this browser, on this origin, can receive pushed reminders. */
export function pushSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    window.isSecureContext &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

const STILL_IN_APP = "Reminders still show here in the app.";

/**
 * What to tell the user when the browser does not allow notifications, so they
 * can change it. "denied" means the browser has blocked this site, so it no
 * longer asks. "default" means the prompt was closed without choosing, or the
 * browser showed only its small bell in the address bar instead of asking.
 * Permission is kept per site, so an address that is new to the browser
 * starts out not allowed, even if another address of the app was allowed.
 */
export function notificationRefusedMessage(permission: NotificationPermission, userAgent: string): string {
  const apple = /iPhone|iPad|iPod/.test(userAgent);
  const safari = /Safari\//.test(userAgent) && !/Chrome|Chromium|CriOS|Edg|FxiOS|Firefox/.test(userAgent);
  if (permission === "denied") {
    const howTo = apple
      ? "To allow them, open your device's Settings, tap Notifications, choose PersonaBot and turn on Allow Notifications. Then open PersonaBot again and turn this on."
      : safari
        ? "To allow them, open the Safari menu, choose Settings, then Websites, then Notifications, and set this site to Allow. Then reload this page and turn this on again."
        : "To allow them, click the icon just left of the web address, open the site settings, and set Notifications to Allow. Then reload this page and turn this on again.";
    return `Notifications are blocked for PersonaBot in this browser. ${howTo} ${STILL_IN_APP}`;
  }
  const retry =
    apple || safari
      ? "Turn this on again and choose Allow when your browser asks."
      : "If a small bell appears at the right end of the address bar, click it and choose Allow. Or turn this on again and choose Allow when your browser asks.";
  return `Your browser did not turn notifications on. ${retry} ${STILL_IN_APP}`;
}

/** The VAPID public key (base64url) as ``pushManager.subscribe`` wants it. */
export function applicationServerKey(base64Url: string): Uint8Array {
  const padded = base64Url.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (base64Url.length % 4)) % 4);
  const raw = atob(padded);
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

function sameKey(a: ArrayBuffer | null | undefined, b: Uint8Array): boolean {
  if (!a || a.byteLength !== b.byteLength) return false;
  const view = new Uint8Array(a);
  return view.every((byte, i) => byte === b[i]);
}

export async function registerServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (!pushSupported()) return null;
  try {
    await navigator.serviceWorker.register(SERVICE_WORKER_URL, { scope: "/" });
    return await navigator.serviceWorker.ready;
  } catch {
    return null;
  }
}

/** This device's subscription, made with ``publicKey`` (a subscription made
 * with an older server key is replaced). Null if the browser refused. */
export async function subscribeToPush(publicKey: string): Promise<PushSubscriptionJSON | null> {
  const registration = await registerServiceWorker();
  if (!registration) return null;
  const key = applicationServerKey(publicKey);
  let subscription = await registration.pushManager.getSubscription();
  if (subscription && !sameKey(subscription.options.applicationServerKey, key)) {
    await subscription.unsubscribe();
    subscription = null;
  }
  subscription ??= await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: key,
  });
  return subscription.toJSON();
}

/** Stops pushes to this device; the endpoint to forget on the server, if any. */
export async function unsubscribeFromPush(): Promise<string | null> {
  if (!pushSupported()) return null;
  const registration = await navigator.serviceWorker.getRegistration("/");
  const subscription = await registration?.pushManager.getSubscription();
  if (!subscription) return null;
  const { endpoint } = subscription;
  await subscription.unsubscribe();
  return endpoint;
}

export async function currentPushSubscription(): Promise<PushSubscriptionJSON | null> {
  if (!pushSupported()) return null;
  const registration = await navigator.serviceWorker.getRegistration("/");
  const subscription = await registration?.pushManager.getSubscription();
  return subscription ? subscription.toJSON() : null;
}
