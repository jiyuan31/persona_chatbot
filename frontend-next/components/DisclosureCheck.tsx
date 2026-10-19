"use client";

import { useEffect, useRef } from "react";
import { KIND_LABELS, type Finding } from "@/lib/disclosure";

export type DisclosureState = {
  original: string;
  findings: Finding[];
  step: "warn" | "review";
  /** The editable suggested version (review step). */
  draft: string;
};

type Props = {
  state: DisclosureState;
  onReview: () => void;
  onSendOriginal: () => void;
  onDraftChange: (draft: string) => void;
  onSendDraft: () => void;
  onBack: () => void;
  onCancel: () => void;
};

function describeChange(f: Finding): string {
  if (!f.edits.length) return "not changed automatically. Consider whether these details are needed.";
  const removed = f.edits.every((e) => e.replacement === "");
  if (removed) return "removed.";
  return `replaced with “${f.edits.map((e) => e.replacement).join("”, “")}”.`;
}

/**
 * Asks before a message with identifying details is sent. Nothing is changed
 * unless the user reviews the suggestion and sends that version.
 */
export function DisclosureCheck({ state, onReview, onSendOriginal, onDraftChange, onSendDraft, onBack, onCancel }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  const draftInput = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (state.step === "warn") heading.current?.focus();
    else draftInput.current?.focus();
  }, [state.step]);

  return (
    <section
      className="disclosure-check"
      aria-labelledby="disclosure-title"
      onKeyDown={(e) => {
        if (e.key === "Escape") onCancel();
      }}
    >
      <h3 id="disclosure-title" ref={heading} tabIndex={-1}>
        {state.step === "warn" ? "Check before sending" : "Review and edit"}
      </h3>

      {state.step === "warn" ? (
        <>
          <p role="alert">
            This message may contain identifying information about you or another person. Would you like to remove
            those details before sending it?
          </p>
          <ul className="disclosure-findings">
            {state.findings.map((f) => (
              <li key={`${f.kind}-${f.start}`}>
                <strong>{KIND_LABELS[f.kind]}:</strong> “{f.text}”
              </li>
            ))}
          </ul>
          <div className="actions">
            <button className="btn btn-primary" onClick={onReview}>
              Review and edit
            </button>
            <button className="btn" onClick={onSendOriginal}>
              Send as written
            </button>
            <button className="btn" onClick={onCancel}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <>
          <label htmlFor="disclosure-draft">Suggested version. You can change it before sending:</label>
          <textarea
            id="disclosure-draft"
            ref={draftInput}
            rows={3}
            maxLength={10_000}
            value={state.draft}
            onChange={(e) => onDraftChange(e.target.value)}
          />
          <p className="disclosure-changes-title">What changed:</p>
          <ul className="disclosure-findings">
            {state.findings.map((f) => (
              <li key={`${f.kind}-${f.start}`}>
                {KIND_LABELS[f.kind]} “{f.text}”: {describeChange(f)}
              </li>
            ))}
          </ul>
          <div className="actions">
            <button className="btn btn-primary" disabled={!state.draft.trim()} onClick={onSendDraft}>
              Send this version
            </button>
            <button className="btn" onClick={onBack}>
              Back
            </button>
            <button className="btn" onClick={onCancel}>
              Cancel
            </button>
          </div>
        </>
      )}
    </section>
  );
}
