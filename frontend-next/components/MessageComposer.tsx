"use client";

import { useEffect, useRef, useState } from "react";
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
};

export function MessageComposer({ draftKey, disabled, placeholder, voiceLanguage = null, onSend }: Props) {
  const [text, setText] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const latest = useRef({ key: draftKey, text: "" });
  const input = useRef<HTMLTextAreaElement>(null);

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
    setText(value);
    latest.current = { key: draftKey, text: value };
    clearTimeout(timer.current);
    timer.current = setTimeout(() => writeDraft(draftKey, value), 300);
  };

  // Identifying details trigger a check before anything leaves the browser.
  const [check, setCheck] = useState<DisclosureState | null>(null);

  const deliver = (value: string) => {
    clearTimeout(timer.current);
    setText("");
    latest.current = { key: draftKey, text: "" };
    writeDraft(draftKey, "");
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
    language: voiceLanguage ?? "en-SG",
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
        <textarea
          ref={input}
          id="composer-input"
          rows={2}
          value={text}
          disabled={disabled || Boolean(check)}
          maxLength={10_000}
          placeholder={placeholder ?? "Type your message here"}
          onChange={(e) => change(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
        />
        {voiceLanguage && voice.mic}
        <button type="submit" className="btn btn-primary" disabled={disabled || Boolean(check) || !text.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}
