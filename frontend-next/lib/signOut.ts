import { api } from "./api";
import { unsubscribeFromPush } from "./push";
import { setNotificationsWanted } from "./reminders";
import { WELCOME_ANSWERED_KEY } from "./signIn";

/** "Switch account" (Account page): after signing out, the Welcome
    screen (app/setup) sees this and goes straight to the provider's account
    picker. */
export const SWITCH_ACCOUNT_PARAM = "switch";
export const SWITCH_ACCOUNT_PATH = `/setup?${SWITCH_ACCOUNT_PARAM}=1`;

/**
 * What this browser kept for the person signing out, cleared so the next
 * person on the device starts clean: unsent drafts, unfinished games, the
 * last-opened conversation, today's mood greeting, and the Welcome choice
 * (so the Welcome screen offers sign-in again). Things about the device
 * rather than the person (hints already shown, sign-in counting) stay.
 */
const PERSONAL_KEYS: (string | RegExp)[] = [
  /^draft:/,
  /^activeGame:/,
  "lastConversationId",
  "mood-greeting-shown",
  WELCOME_ANSWERED_KEY,
];

export type KeyedStorage = Pick<Storage, "length" | "key" | "removeItem">;

export function clearPersonalStorage(stores: (KeyedStorage | null)[]): void {
  for (const store of stores) {
    if (!store) continue;
    try {
      // Collect first: removing while walking by index skips keys.
      const all = Array.from({ length: store.length }, (_, i) => store.key(i)).filter(
        (k): k is string => k !== null,
      );
      for (const k of all) {
        if (PERSONAL_KEYS.some((p) => (typeof p === "string" ? p === k : p.test(k)))) store.removeItem(k);
      }
    } catch {
      /* blocked storage: nothing was kept there */
    }
  }
}

function browserStores(): (KeyedStorage | null)[] {
  const get = (pick: () => Storage) => {
    try {
      return pick();
    } catch {
      return null;
    }
  };
  return [get(() => sessionStorage), get(() => localStorage)];
}

/**
 * Sign out on this device, in this order:
 * 1. While still signed in, stop reminder notifications here and forget this
 *    device's subscription on the server. Otherwise the account's reminders,
 *    which show the person's own words, could keep appearing on a shared
 *    device. Best effort: the browser-side unsubscribe already stops them.
 * 2. End the session. Throws if the server could not; the caller says so.
 *    Notifications then stay off; the person can turn them on again.
 * 3. Clear what this browser kept for the person.
 * Signing in again on this device means turning notifications on again.
 */
export async function signOutOfDevice(): Promise<void> {
  const endpoint = await unsubscribeFromPush().catch((err) => {
    console.warn("Unsubscribing from push failed.", err);
    return null;
  });
  if (endpoint) {
    await api
      .deletePushSubscription(endpoint)
      .catch((err) => console.warn("Deleting the push subscription failed.", err));
  }
  setNotificationsWanted(false);
  await api.logout();
  clearPersonalStorage(browserStores());
}
