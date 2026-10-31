import { describe, expect, it } from "vitest";
import { editableMessageId, withoutEditedTurn } from "@/lib/editing";
import type { ChatMessage } from "@/lib/types";

const msg = (id: string, role: ChatMessage["role"], metadata: ChatMessage["metadata"] = {}): ChatMessage => ({
  id,
  role,
  content: id,
  created_at: "2026-10-27T10:00:00Z",
  metadata,
});

const history = [msg("greeting", "assistant", { greeting: true }), msg("u1", "user"), msg("a1", "assistant"), msg("u2", "user"), msg("a2", "assistant")];

describe("editing the last message", () => {
  it("only the user's last message can be edited", () => {
    expect(editableMessageId(history, { busy: false })).toBe("u2");
    expect(editableMessageId([msg("greeting", "assistant")], { busy: false })).toBeNull();
  });

  it("nothing can be edited while a reply is on its way", () => {
    expect(editableMessageId(history, { busy: true })).toBeNull();
    expect(editableMessageId([...history, msg("temp-1", "user", { pending: true })], { busy: false })).toBeNull();
    expect(editableMessageId([...history, msg("u3", "user", { failed: true })], { busy: false })).toBeNull();
  });

  it("reply-control presses are not editable", () => {
    expect(editableMessageId([...history, msg("u3", "user", { interaction: "pause" })], { busy: false })).toBeNull();
  });

  it("a press saved without its own mark is recognised by its reply", () => {
    // Saved before the backend marked the press itself ("Keep talking").
    const pressed = [...history, msg("u3", "user"), msg("a3", "assistant", { interaction: "keep_talking" })];
    expect(editableMessageId(pressed, { busy: false })).toBeNull();
    // A typed message followed by an ordinary reply stays editable.
    expect(editableMessageId([...history, msg("u3", "user"), msg("a3", "assistant")], { busy: false })).toBe("u3");
  });

  it("an edit removes the message and its reply, and nothing earlier", () => {
    expect(withoutEditedTurn(history, "u2").map((m) => m.id)).toEqual(["greeting", "u1", "a1"]);
    expect(withoutEditedTurn(history, undefined)).toBe(history);
    expect(withoutEditedTurn(history, "gone")).toBe(history);
  });
});
