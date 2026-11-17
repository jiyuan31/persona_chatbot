"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { detectDisclosures, suggestRedaction } from "@/lib/disclosure";
import { readDraft, writeDraft } from "@/lib/drafts";
import { DisclosureCheck, type DisclosureState } from "./DisclosureCheck";
import { useVoiceInput } from "./VoiceInput";

type Props = {
  /** Draft key: the conversation id, or "new". */
  draftKey: string;
  disabled: boolean;
  placeholder?: string;
  /** Voice transcription language; null hides the microphone (voice input turned off). */
  voiceLanguage?: string | null;
  onSend: (text: string) => void;
  /** The text of the message being edited, or null when not editing. */
  editText?: string | null;
  onCancelEdit?: () => void;
  /** A standing line under the box (the safety note); omitted while it is unknown. */
  note?: string;
  /** The same line, short enough for one line on a phone, shown there instead. */
  shortNote?: string;
};

export function MessageComposer({
  draftKey,
  disabled,
  placeholder,
  voiceLanguage = null,
  onSend,
  editText = null,
  onCancelEdit,
  note,
  shortNote,
}: Props) {
  const [text, setText] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const latest = useRef({ key: draftKey, text: "" });
  const input = useRef<HTMLTextAreaElement>(null);

  // The box is as tall as what is in it: one line on a phone (two elsewhere,
  // styles/layout.css) growing as you type, up to its max-height, then it
  // scrolls. A fixed three-line box took room the conversation needed.
  useLayoutEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight + el.offsetHeight - el.clientHeight}px`;
  }, [text]);

  // Editing the last message puts its text in the box; whatever was typed
  // before comes back when the edit is sent or cancelled.
  const beforeEdit = useRef<string | null>(null);
  const editing = editText !== null;
  useEffect(() => {
    if (editText !== null) {
      if (beforeEdit.current === null) beforeEdit.current = latest.current.text;
      setText(editText);
      latest.current = { key: draftKey, text: editText };
      const el = input.current;
      if (el) {
        el.focus();
        requestAnimationFrame(() => el.setSelectionRange(el.value.length, el.value.length));
      }
    } else if (beforeEdit.current !== null) {
      const restored = beforeEdit.current;
      beforeEdit.current = null;
      setText(restored);
      latest.current = { key: draftKey, text: restored };
      writeDraft(draftKey, restored);
    }
  }, [editText, draftKey]);

  // Restore this conversation's draft on mount (the panel is re-keyed per conversation).
  useEffect(() => {
    const d = readDraft(draftKey);
    setText(d);
    latest.current = { key: draftKey, text: d };
  }, [draftKey]);

  // Flush any pending debounced write when switching away.
  useEffect(
    () => () => {
      clearTimeout(timer.current);
      writeDraft(latest.current.key, latest.current.text);
    },
    [],
  );

  const change = (value: string) => {
    // Typing is moving on: "I didn't hear anything..." stayed up otherwise.
    if (value) voice.clearNotice();
    setText(value);
    latest.current = { key: draftKey, text: value };
    clearTimeout(timer.current);
    // An edit in progress is not saved as the conversation's draft.
    if (!editing) timer.current = setTimeout(() => writeDraft(draftKey, value), 300);
  };

  // Identifying details trigger a check before anything leaves the browser.
  const [check, setCheck] = useState<DisclosureState | null>(null);

  const deliver = (value: string) => {
    clearTimeout(timer.current);
    setText("");
    latest.current = { key: draftKey, text: "" };
    if (!editing) writeDraft(draftKey, "");
    setCheck(null);
    onSend(value);
  };

  const sendChecked = (value: string) => {
    const findings = detectDisclosures(value);
    const fromVoice = text.trim() !== value;
    if (!findings.length) {
      // A voice transcript is sent without touching anything typed in the box.
      if (fromVoice) onSend(value);
      else deliver(value);
      return;
    }
    if (fromVoice) change(value); // keep the transcript if the user cancels
    setCheck({ original: value, findings, step: "warn", draft: suggestRedaction(value, findings) });
  };

  const submit = () => {
    const value = text.trim();
    if (!value || disabled || check) return;
    voice.clearNotice();
    sendChecked(value);
  };

  const cancelCheck = () => setCheck(null);

  // When the check closes, focus returns to the (re-enabled) message box.
  const hadCheck = useRef(false);
  useEffect(() => {
    if (hadCheck.current && !check) input.current?.focus();
    hadCheck.current = Boolean(check);
  }, [check]);

  const voice = useVoiceInput({
    language: voiceLanguage ?? "en-US",
    disabled: disabled || Boolean(check),
    onSend: sendChecked,
    onEdit: (transcript) => {
      change(transcript);
      input.current?.focus(); // the button that had focus is about to disappear
    },
  });

  return (
    <div className="composer-area">
      {check && (
        <DisclosureCheck
          state={check}
          onReview={() => setCheck({ ...check, step: "review" })}
          onSendOriginal={() => deliver(check.original)}
          onDraftChange={(draft) => setCheck({ ...check, draft })}
          onSendDraft={() => deliver(check.draft.trim())}
          onBack={() => setCheck({ ...check, step: "warn" })}
          onCancel={cancelCheck}
        />
      )}
      {voiceLanguage && voice.panel}
      {editing && (
        <div className="editing-bar" role="status">
          <span>Editing your last message. Sending it replaces the message and its reply.</span>
          <button type="button" className="btn" onClick={() => onCancelEdit?.()}>
            Cancel edit
          </button>
        </div>
      )}
      <form
        className={voice.recording ? "composer recording" : "composer"}
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <label htmlFor="composer-input" className="sr-only">
          Your message
        </label>
        {/* Not disabled while a reply is coming: a disabled box drops keyboard
            focus, and the next message can be typed meanwhile. Send stays off. */}
        <textarea
          ref={input}
          id="composer-input"
          rows={1}
          value={text}
          disabled={Boolean(check)}
          maxLength={10_000}
          placeholder={editing ? "Edit your message" : (placeholder ?? "Type a message")}
          onChange={(e) => change(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            } else if (e.key === "Escape" && editing) {
              onCancelEdit?.();
            }
          }}
        />
        {voiceLanguage && voice.mic}
        <button type="submit" className="btn btn-primary" disabled={disabled || Boolean(check) || !text.trim()}>
          {editing ? "Send edit" : "Send"}
        </button>
      </form>
      {note && (
        <p className="composer-note">
          {shortNote ? (
            <>
              <span className="wide-only">{note}</span>
              <span className="phone-only">{shortNote}</span>
            </>
          ) : (
            note
          )}
        </p>
      )}
    </div>
  );
}
