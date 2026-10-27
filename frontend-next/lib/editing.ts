import type { ChatMessage } from "./types";

/**
 * The id of the message the user may edit, or null: only their last typed
 * message, once it is saved and nothing is being sent. Presses of reply
 * controls ("Pause here") are not editable.
 */
export function editableMessageId(messages: ChatMessage[], { busy }: { busy: boolean }): string | null {
  if (busy) return null;
  const last = [...messages].reverse().find((m) => m.role === "user");
  if (!last) return null;
  const saved = !last.id.startsWith("temp-") && !last.metadata?.pending && !last.metadata?.failed;
  return saved && !last.metadata?.interaction ? last.id : null;
}

/** The messages left once `replaces` and everything after it (its reply) are removed. */
export function withoutEditedTurn(messages: ChatMessage[], replaces: string | undefined): ChatMessage[] {
  const cut = replaces ? messages.findIndex((m) => m.id === replaces) : -1;
  return cut >= 0 ? messages.slice(0, cut) : messages;
}
