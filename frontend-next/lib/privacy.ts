import type { PrivacyMode, SessionType } from "./types";

/**
 * The mode a new conversation starts in, so the user can type straight away:
 * saved, except "Reflect on my day", which starts private (reflections are
 * the most personal, and a private session can still save a summary).
 */
export function defaultPrivacyMode(purpose: SessionType): PrivacyMode {
  return purpose === "journal" ? "ephemeral" : "saved";
}

/**
 * The banner's switch by the message box, offered until the first message is
 * sent: the other mode, and the words on its button.
 */
export function privacySwitch(mode: PrivacyMode): { to: PrivacyMode; label: string } {
  return mode === "saved" ? { to: "ephemeral", label: "Make private" } : { to: "saved", label: "Save it instead" };
}
