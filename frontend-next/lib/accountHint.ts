// Set once the "sign in to keep it" hint has been shown in this browser.
const SHOWN_KEY = "pb.accountHintShown";

type HintStorage = Pick<Storage, "getItem" | "setItem">;

function browserStorage(): HintStorage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/**
 * True the first time only: the hint is offered once per browser, after the
 * first thing a guest saves. Without storage it is never shown, rather than
 * shown after every save.
 */
export function claimAccountHint(storage: HintStorage | null = browserStorage()): boolean {
  try {
    if (!storage || storage.getItem(SHOWN_KEY)) return false;
    storage.setItem(SHOWN_KEY, "1");
    return true;
  } catch {
    return false;
  }
}
