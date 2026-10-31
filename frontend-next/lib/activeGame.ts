// The unfinished game session per conversation, so "Resume game" survives a
// reload. The backend has no lookup for it. Storage can throw, so every access
// is wrapped; without it, a paused game simply cannot be resumed from here.
// `null` is the Games page, whose games belong to no conversation.
const key = (conversationId: string | null) => `activeGame:${conversationId ?? "games-page"}`;

export function getActiveGame(conversationId: string | null): string | null {
  try {
    return localStorage.getItem(key(conversationId));
  } catch {
    return null;
  }
}

export function setActiveGame(conversationId: string | null, sessionId: string | null) {
  try {
    if (sessionId) localStorage.setItem(key(conversationId), sessionId);
    else localStorage.removeItem(key(conversationId));
  } catch {
    /* ignore */
  }
}
