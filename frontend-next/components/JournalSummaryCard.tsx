"use client";

import { LoadingLine } from "./LoadingLine";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { formatDay } from "@/lib/dates";
import { keys } from "@/lib/queryKeys";
import { userQuotes } from "@/lib/summaryQuotes";
import type { JournalEntry } from "@/lib/types";
import { AccountHint } from "./AccountHint";
import { MenuIcon } from "./MenuIcons";

/**
 * `earlier`: the latest summary already saved from this conversation, if any;
 * `replace`: the user's choice to save over it rather than keep both.
 * `title` is the name the user will save it under: the suggested one, or the
 * earlier entry's when replacing it, until they type their own (`named`).
 */
type Draft = {
  title: string;
  suggested: string;
  named: boolean;
  summary: string;
  /** The user changed the summary text (writing it again would replace that). */
  edited: boolean;
  earlier: JournalEntry | null;
  replace: boolean;
};

const defaultName = (d: Pick<Draft, "suggested" | "earlier">, replace: boolean) =>
  (replace && d.earlier?.title) || d.suggested;

type State =
  | { step: "idle" }
  | { step: "loading" }
  | ({ step: "ready"; error?: string } & Draft)
  | ({ step: "saving" } & Draft)
  // A new version is being written; the current one stays on screen.
  | ({ step: "rewriting" } & Draft)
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
  alsoRemember = false,
  alsoKeep = false,
}: {
  conversationId: string;
  isPrivate: boolean;
  /** A journaling session: the summary is of what the user shared. */
  reflection?: boolean;
  /** True once there is something to summarize and no reply is in flight. */
  canSummarize: boolean;
  /** The user just pressed "Pause here": a natural moment to keep a record. */
  afterPause?: boolean;
  /** "Remember something from today" is offered beside it (ChatPanel). */
  alsoRemember?: boolean;
  /** A private session: "Keep this conversation" is offered beside it. */
  alsoKeep?: boolean;
}) {
  const qc = useQueryClient();
  const [state, setState] = useState<State>({ step: "idle" });

  // "The summary was saved" belongs to the moment of saving: once the
  // conversation moves on (a new message is sent), clear it, or it stays
  // under every later reply. The card itself lasts for the conversation.
  useEffect(() => {
    if (!canSummarize) setState((s) => (s.step === "done" || s.step === "error" ? { step: "idle" } : s));
  }, [canSummarize]);

  // Closing the pop-up while the summary is being written abandons that
  // request: its late answer must not reopen the pop-up.
  const attempt = useRef(0);

  const summarize = async () => {
    const mine = ++attempt.current;
    setState({ step: "loading" });
    try {
      const [result, saved] = await Promise.all([
        api.journalSummary(conversationId),
        // Not knowing about an earlier save only means it is not offered for replacing.
        api.journalFor(conversationId).catch(() => ({ entries: [] })),
      ]);
      const earlier = saved.entries[0] ?? null;
      if (mine === attempt.current) {
        const replace = earlier !== null;
        setState({
          step: "ready",
          title: defaultName({ suggested: result.title, earlier }, replace),
          suggested: result.title,
          named: false,
          summary: result.summary,
          edited: false,
          earlier,
          replace,
        });
      }
    } catch (err) {
      if (mine === attempt.current) {
        setState({ step: "error", message: (err as ApiError).message || "A summary could not be made. Please try again." });
      }
    }
  };

  // "Get a new summary": the assistant writes a fresh version of the text. A name the user
  // typed and their Replace/Keep choice stay as they are.
  const rewrite = async () => {
    if (state.step !== "ready") return;
    const { step: _step, error: _error, ...draft } = state;
    const mine = ++attempt.current;
    setState({ step: "rewriting", ...draft });
    try {
      const result = await api.journalSummary(conversationId);
      if (mine !== attempt.current) return;
      const next = { ...draft, suggested: result.title, summary: result.summary, edited: false };
      setState({ step: "ready", ...next, title: draft.named ? draft.title : defaultName(next, draft.replace) });
    } catch {
      if (mine === attempt.current) {
        setState({ step: "ready", ...draft, error: "A new summary could not be made. Your summary is unchanged." });
      }
    }
  };

  // Close (the cross), Esc and "Don't save" are one choice: nothing is saved,
  // screen readers hear so, and "Save summary" stays offered to try again.
  // A summary still being written is dropped.
  const dismiss = () => {
    attempt.current += 1;
    setState({ step: "done", saved: false, message: "Nothing was saved." });
  };

  const save = async (kind: "summary" | "entry") => {
    if (state.step !== "ready") return;
    const { step: _step, error: _error, ...draft } = state;
    const replacing = draft.replace && draft.earlier !== null;
    setState({ step: "saving", ...draft });
    try {
      await api.saveJournalEntry({
        conversation_id: conversationId,
        kind,
        title: draft.title.trim(),
        summary: draft.summary.trim() || null,
        ...(replacing ? { replaces_entry_id: draft.earlier!.id } : {}),
      });
      qc.invalidateQueries({ queryKey: keys.journal });
      setState({
        step: "done",
        saved: true,
        message: replacing
          ? "Your saved summary was updated."
          : kind === "summary"
            ? "The summary was saved."
            : "The summary and the conversation were saved.",
      });
    } catch {
      setState({ step: "ready", ...draft, error: "We could not save it. Please try again." });
    }
  };

  const open =
    state.step === "loading" || state.step === "ready" || state.step === "saving" || state.step === "rewriting";
  const busy = state.step === "saving" || state.step === "rewriting";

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
          {alsoKeep
            ? "Before you go: you can keep a short summary, or keep the whole conversation in your history. Otherwise it is deleted when you leave."
            : alsoRemember
              ? "Before you go: you can keep a short summary, or have me remember something from today. Nothing is saved unless you choose."
              : "If you like, you can keep a short summary of what you shared today. Nothing is saved unless you choose."}
        </p>
      )}
      {/* Up front after a pause; otherwise grey, at the end of the reply buttons (ChatPanel). */}
      <button
        className={afterPause ? "btn btn-primary" : "btn extra-action"}
        disabled={!canSummarize || open}
        onClick={summarize}
      >
        Save summary
      </button>
      {state.step === "error" && (
        <p className="field-error summary-notice" role="alert">
          {state.message}
        </p>
      )}
      {state.step === "done" &&
        (state.saved ? (
          <p className="summary-notice" role="status" ref={notice}>
            <MenuIcon name="check" />
            {state.message} <Link href="/chat/summaries">Open Summaries</Link>
          </p>
        ) : (
          // They closed it without saving: no need to show it, only to say it for screen readers.
          <p className="sr-only" role="status">
            {state.message}
          </p>
        ))}
      <AccountHint when={saved} />

      <SummaryDialog
        open={open}
        // Esc or the close button: the same as "Don't save" (dismiss).
        onDismiss={() => state.step !== "saving" && dismiss()}
      >
        <h3 id="journal-summary-title">Your private summary</h3>
        {state.step === "loading" ? (
          <LoadingLine>Writing a private summary…</LoadingLine>
        ) : state.step === "ready" || state.step === "saving" || state.step === "rewriting" ? (
          <>
            <p className="hint">
              Only you can see this, and it is not saved unless you choose to. You can change the words first.
              {isPrivate
                ? " Saving keeps a copy in History, under Summaries, even after this private session ends."
                : " A saved summary stays in History, under Summaries, even if you delete this conversation."}
            </p>
            <label htmlFor="journal-summary-name" className="summary-field-label">
              Name
            </label>
            <input
              id="journal-summary-name"
              className="text-input summary-name"
              value={state.title}
              maxLength={200}
              disabled={busy}
              autoFocus
              aria-describedby="journal-summary-name-hint"
              onChange={(e) => setState({ ...state, title: e.target.value, named: true })}
            />
            <p id="journal-summary-name-hint" className="hint">
              How it is listed in History, under Summaries. You can change it later.
            </p>
            <label htmlFor="journal-summary-text" className="summary-field-label">
              Summary
            </label>
            <textarea
              id="journal-summary-text"
              rows={8}
              maxLength={4000}
              value={state.summary}
              disabled={busy}
              aria-describedby="journal-summary-words-hint"
              onChange={(e) => setState({ ...state, summary: e.target.value, edited: true })}
            />
            {/* What the user said, apart from what the assistant wrote (lib/summaryQuotes.ts). */}
            <p id="journal-summary-words-hint" className="hint summary-words-hint">
              Words in quotation marks are your own, copied from the conversation. The rest I wrote.
            </p>
            {userQuotes(state.summary).length > 0 && (
              <div className="summary-own-words">
                <span className="summary-own-words-label">Your words in it:</span>
                <ul>
                  {userQuotes(state.summary).map((quote, i) => (
                    <li key={i} className="user-words">
                      “{quote}”
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div className="summary-rewrite">
              <button
                type="button"
                className="btn"
                disabled={busy}
                aria-describedby={state.edited ? "journal-summary-rewrite-hint" : undefined}
                onClick={rewrite}
              >
                {state.step === "rewriting" ? "Making a new summary…" : "Get a new summary"}
              </button>
              {state.edited && (
                <span id="journal-summary-rewrite-hint" className="hint">
                  A new summary replaces the changes you made.
                </span>
              )}
            </div>
            {state.earlier && (
              <fieldset className="setup-step summary-replace" disabled={busy}>
                <legend>You already saved a summary of this conversation on {formatDay(state.earlier.created_at)}.</legend>
                <div className="choice-list">
                  <label className="choice">
                    <input
                      type="radio"
                      name="summary-replace"
                      checked={state.replace}
                      onChange={() =>
                        setState({ ...state, replace: true, title: state.named ? state.title : defaultName(state, true) })
                      }
                    />
                    <span className="choice-label">Replace it with this one</span>
                  </label>
                  <label className="choice">
                    <input
                      type="radio"
                      name="summary-replace"
                      checked={!state.replace}
                      onChange={() =>
                        setState({ ...state, replace: false, title: state.named ? state.title : defaultName(state, false) })
                      }
                    />
                    <span className="choice-label">Keep it, and save this as a new one</span>
                  </label>
                </div>
              </fieldset>
            )}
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
                onClick={dismiss}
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
        <MenuIcon name="close" />
      </button>
      {children}
    </dialog>
  );
}
