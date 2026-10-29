"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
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

  const summarize = async () => {
    setState({ step: "loading" });
    try {
      const result = await api.journalSummary(conversationId);
      setState({ step: "ready", title: result.title, summary: result.summary });
    } catch (err) {
      setState({ step: "error", message: (err as ApiError).message || "A summary could not be made. Please try again." });
    }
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

  if (state.step === "idle" || state.step === "error") {
    return (
      <div className="journal-summary-offer">
        {state.step === "error" && (
          <p className="field-error" role="alert">
            {state.message}
          </p>
        )}
        {afterPause && state.step === "idle" && (
          <p className="hint">If you like, you can keep a short summary of what you shared today. Nothing is saved unless you choose.</p>
        )}
        <button className={afterPause ? "btn btn-primary" : "btn"} disabled={!canSummarize} onClick={summarize}>
          Summarize and choose what to keep
        </button>
      </div>
    );
  }

  if (state.step === "loading") {
    return (
      <p className="journal-summary-offer" role="status">
        Writing a private summary…
      </p>
    );
  }

  if (state.step === "done") {
    return (
      <p className="journal-summary-offer" role="status">
        {state.message} {state.saved && <Link href="/chat/summaries">Open Saved summaries</Link>}
      </p>
    );
  }

  const busy = state.step === "saving";
  return (
    <section className="journal-summary" aria-labelledby="journal-summary-title">
      <h3 id="journal-summary-title">Your private summary</h3>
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
        rows={4}
        maxLength={4000}
        value={state.summary}
        disabled={busy}
        onChange={(e) => setState({ ...state, summary: e.target.value })}
      />
      {state.step === "ready" && state.error && (
        <p className="field-error" role="alert">
          {state.error}
        </p>
      )}
      <div className="actions">
        <button className="btn btn-primary" disabled={busy || !state.summary.trim()} onClick={() => save("summary")}>
          Save summary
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
    </section>
  );
}
