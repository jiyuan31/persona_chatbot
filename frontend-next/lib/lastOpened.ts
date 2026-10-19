// Last-opened conversation, for the desktop /chat redirect. Optional
// convenience only: storage can throw, so everything is wrapped.
const KEY = "lastConversationId";

export function getLastOpened(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function setLastOpened(id: string | null) {
  try {
    if (id) localStorage.setItem(KEY, id);
    else localStorage.removeItem(KEY);
  } catch {
    /* ignore */
  }
}
