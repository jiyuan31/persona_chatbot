/**
 * "New conversation" while already on /chat/new (at the saved / private
 * choice, or at the greeting before the first message): the link goes to the
 * page that is already open, so nothing changed and the person was stuck at
 * that step. The links announce the click as well, and the page starts a
 * fresh panel (app/chat/new/page.tsx).
 */
const EVENT = "persona:new-conversation";

/**
 * Set by a "New conversation" click, so the start screen it opens knows the
 * person asked for something new and does not offer to continue an old
 * conversation (lib/continueConversation.ts). Arriving any other way (a
 * reload, the /chat redirect, signing in) leaves it unset.
 */
let requested = false;

/** onClick of every link to /chat/new. */
export function announceNewConversation(): void {
  requested = true;
  window.dispatchEvent(new Event(EVENT));
}

/** Runs ``handler`` on each announcement; returns the cleanup. */
export function onNewConversation(handler: () => void): () => void {
  window.addEventListener(EVENT, handler);
  return () => window.removeEventListener(EVENT, handler);
}

/** Whether the start screen being opened came from a "New conversation" click. */
export function newConversationRequested(): boolean {
  return requested;
}

/** Called once that start screen has read it. */
export function clearNewConversationRequest(): void {
  requested = false;
}
