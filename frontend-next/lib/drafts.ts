// Per-conversation drafts. sessionStorage can throw (private mode, blocked
// storage), so every access is wrapped and the UI works without it.
const key = (id: string) => `draft:${id}`;

export function readDraft(id: string): string {
  try {
    return sessionStorage.getItem(key(id)) ?? "";
  } catch {
    return "";
  }
}

export function writeDraft(id: string, text: string) {
  try {
    if (text) sessionStorage.setItem(key(id), text);
    else sessionStorage.removeItem(key(id));
  } catch {
    /* ignore */
  }
}

export function moveDraft(from: string, to: string) {
  writeDraft(to, readDraft(from));
  writeDraft(from, "");
}
