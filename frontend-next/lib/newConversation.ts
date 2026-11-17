/**
 * "New conversation" while already on /chat/new (at the saved / private
 * choice, or at the greeting before the first message): the link goes to the
 * page that is already open, so nothing changed and the person was stuck at
 * that step. The links announce the click as well, and the page starts a
 * fresh panel (app/chat/new/page.tsx).
 */
const EVENT = "persona:new-conversation";

/** onClick of every link to /chat/new. */
export function announceNewConversation(): void {
  window.dispatchEvent(new Event(EVENT));
}

/** Runs ``handler`` on each announcement; returns the cleanup. */
export function onNewConversation(handler: () => void): () => void {
  window.addEventListener(EVENT, handler);
  return () => window.removeEventListener(EVENT, handler);
}
