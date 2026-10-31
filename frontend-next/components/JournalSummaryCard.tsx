"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { keys } from "@/lib/queryKeys";

type State =
  | { step: "idle" }
  | { step: "loading" }
  | { step: "ready"; title: string; summary: string; error?: string }
  | { step: "saving"; title: string; summary: string }
  | { step: "done"; message: string; saved: boolean }
  | { step: "error"; message: string };

/**
 * "Offer a private summary, then the user chooses whether to save anything."
 * The summary is only shown; nothing is stored unless a save button is pressed.
 * Offered in every conversation; a saved summary outlives the conversation.
 */
export function JournalSummaryCard({
  conversationId,
  isPrivate,
  reflection = false,
  canSummarize,
  afterPause = false,
}: {
  conversationId: string;
  isPrivate: boolean;
  /** A journaling session: the summary is of what the user shared. */
  reflection?: boolean;
  /** True once there is something to summarize and no reply is in flight. */
  canSummarize: boolean;
  /** The user just pressed "Pause here": a natural moment to keep a record. */
  afterPause?: boolean;
}) {
  const qc = useQueryClient();
  const [state, setState] = useState<State>({ step: "idle" });

  // Closing the pop-up while the summary is being written abandons that
  // request: its late answer must not reopen the pop-up.
  const attempt = useRef(0);

  const summarize = async () => {
    const mine = ++attempt.current;
    setState({ step: "loading" });
    try {
      const result = await api.journalSummary(conversationId);
      if (mine === attempt.current) setState({ step: "ready", title: result.title, summary: result.summary });
    } catch (err) {
      if (mine === attempt.current) {
        setState({ step: "error", message: (err as ApiError).message || "A summary could not be made. Please try again." });
      }
    }
  };

  const dismiss = () => {
    attempt.current += 1;
    setState({ step: "idle" });
  };

  const save = async (kind: "summary" | "entry") => {
    if (state.step !== "ready") return;
    const { title, summary } = state;
    setState({ step: "saving", title, summary });
    try {
      await api.saveJournalEntry({ conversation_id: conversationId, kind, title, summary: summary.trim() || null });
      qc.invalidateQueries({ queryKey: keys.journal });
      setState({
        step: "done",
        saved: true,
        message: kind === "summary" ? "The summary was saved." : "The summary and the conversation were saved.",
      });
    } catch {
      setState({ step: "ready", title, summary, error: "We could not save it. Please try again." });
    }
  };

  const open = state.step === "loading" || state.step === "ready" || state.step === "saving";
  const busy = state.step === "saving";

  // The confirmation appears under the buttons, often just below the visible
  // part of the conversation: bring it into view.
  const notice = useRef<HTMLParagraphElement>(null);
  const saved = state.step === "done" && state.saved;
  useEffect(() => {
    if (saved) notice.current?.scrollIntoView({ block: "nearest" });
  }, [saved]);

  // The button is always there (even after saving, to summarize again later),
  // so the row under the reply never changes shape. Messages are separate
  // pieces the row places itself: the pause hint above the buttons, the
  // result below them (styles/layout.css, .reply-extras).
  return (
    <>
      {afterPause && state.step === "idle" && (
        <p className="hint summary-lead">
          If you like, you can keep a short summary of what you shared today. Nothing is saved unless you choose.
        </p>
      )}
      <button className={afterPause ? "btn btn-primary" : "btn"} disabled={!canSummarize || open} onClick={summarize}>
        Summarize and choose what to keep
      </button>
      {state.step === "error" && (
        <p className="field-error summary-notice" role="alert">
          {state.message}
        </p>
      )}
      {state.step === "done" &&
        (state.saved ? (
          <p className="summary-notice" role="status" ref={notice}>
            <span aria-hidden="true">✓ </span>
            {state.message} <Link href="/chat/summaries">Open Saved summaries</Link>
          </p>
        ) : (
          // They just chose "Don't save": no need to show it, only to say it for screen readers.
          <p className="sr-only" role="status">
            {state.message}
          </p>
        ))}

      <SummaryDialog
        open={open}
        // Esc or the close button: nothing is saved, and the button is offered again.
        onDismiss={() => !busy && dismiss()}
      >
        <h3 id="journal-summary-title">Your private summary</h3>
        {state.step === "loading" ? (
          <p role="status">Writing a private summary…</p>
        ) : state.step === "ready" || state.step === "saving" ? (
          <>
            <p className="hint">
              Only you can see this, and it is not saved unless you choose to. You can change the words first.
              {isPrivate
                ? " Saving keeps a copy in Saved summaries even after this private session ends."
                : " A saved summary stays in Saved summaries even if you delete this conversation."}
            </p>
            <label htmlFor="journal-summary-text" className="sr-only">
              Summary
            </label>
            <textarea
              id="journal-summary-text"
              rows={8}
              maxLength={4000}
              value={state.summary}
              disabled={busy}
              autoFocus
              onChange={(e) => setState({ ...state, summary: e.target.value })}
            />
            {state.step === "ready" && state.error && (
              <p className="field-error" role="alert">
                {state.error}
              </p>
            )}
            <div className="actions">
              <button className="btn btn-primary" disabled={busy || !state.summary.trim()} onClick={() => save("summary")}>
                {busy ? "Saving…" : "Save summary"}
              </button>
              {/* Only a private session needs a copy: a saved one is already in the history. */}
              {isPrivate && (
                <button className="btn" disabled={busy} onClick={() => save("entry")}>
                  {reflection ? "Save whole entry" : "Save summary and conversation"}
                </button>
              )}
              <button
                className="btn"
                disabled={busy}
                onClick={() => setState({ step: "done", saved: false, message: "Nothing was saved." })}
              >
                Don’t save
              </button>
            </div>
          </>
        ) : null}
      </SummaryDialog>
    </>
  );
}

/**
 * A modal pop-up (the browser's own dialog: focus stays inside while it is
 * open and returns to the Summarize button when it closes).
 */
function SummaryDialog({
  open,
  onDismiss,
  children,
}: {
  open: boolean;
  onDismiss: () => void;
  children: React.ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  return (
    <dialog
      ref={dialog}
      className="journal-summary summary-dialog"
      aria-labelledby="journal-summary-title"
      onCancel={(e) => {
        e.preventDefault(); // close through state, so React and the dialog agree
        onDismiss();
      }}
    >
      <button type="button" className="btn dialog-close" aria-label="Close without saving" onClick={onDismiss}>
        ✕
      </button>
      {children}
    </dialog>
  );
}
