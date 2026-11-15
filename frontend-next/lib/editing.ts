import type { ChatMessage } from "./types";

/**
 * The id of the message the user may edit, or null: only their last typed
 * message, once it is saved and nothing is being sent. Presses of reply
 * controls ("Pause here") are not editable.
 */
export function editableMessageId(messages: ChatMessage[], { busy }: { busy: boolean }): string | null {
  if (busy) return null;
  let index = messages.length - 1;
  while (index >= 0 && messages[index].role !== "user") index -= 1;
  if (index < 0) return null;
  const last = messages[index];
  const saved = !last.id.startsWith("temp-") && !last.metadata?.pending && !last.metadata?.failed;
  // Messages saved before the press itself was marked: its reply is.
  const reply = messages.slice(index + 1).find((m) => m.role === "assistant");
  const pressed = Boolean(last.metadata?.interaction || last.metadata?.check_in_mood || reply?.metadata?.interaction);
  return saved && !pressed ? last.id : null;
}

/** The messages left once `replaces` and everything after it (its reply) are removed. */
export function withoutEditedTurn(messages: ChatMessage[], replaces: string | undefined): ChatMessage[] {
  const cut = replaces ? messages.findIndex((m) => m.id === replaces) : -1;
  return cut >= 0 ? messages.slice(0, cut) : messages;
}
