"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { APP_LOCALE } from "@/lib/dates";
import { localDay } from "@/lib/moodGreeting";
import { keys } from "@/lib/queryKeys";
import type { SummaryMemorySuggestion } from "@/lib/types";
import { MEMORIES_HREF } from "./HistoryTabs";

const UNTIL = new Intl.DateTimeFormat(APP_LOCALE, { weekday: "short", month: "short", day: "numeric" });

/** "kept until Mon, Dec 14": a plan is kept that many days from today, then dropped. */
export function keptUntil(days: number, now = new Date()): string {
  return `kept until ${UNTIL.format(new Date(now.getFullYear(), now.getMonth(), now.getDate() + days))}`;
}

type Suggestions = { suggestions: SummaryMemorySuggestion[]; nothing_new?: boolean };

type State =
  | { step: "idle" }
  | { step: "loading" }
  | { step: "choosing"; suggestions: SummaryMemorySuggestion[]; ticked: Set<number>; saving: boolean; error?: string }
  | { step: "done"; saved: number; already: string[] }
  | { step: "none"; nothingNew: boolean }
  | { step: "off" }
  | { step: "error"; message: string };

/**
 * Facts worth remembering, each to tick (none ticked to begin with); only
 * the ticked ones become memories (Memories). Used for a saved
 * summary ("Remember from this summary") and after Pause here ("Remember
 * something from today"); what is looked at is never changed.
 */
export function RememberFacts({
  label,
  ariaLabel,
  noneText,
  buttonClassName = "btn",
  suggest,
  keep: keepChosen,
}: {
  label: string;
  ariaLabel?: string;
  /** Nothing worth keeping was found. */
  noneText: string;
  buttonClassName?: string;
  suggest: (localToday: string) => Promise<Suggestions>;
  keep: (chosen: SummaryMemorySuggestion[]) => Promise<{ saved: unknown[]; already: string[] }>;
}) {
  const qc = useQueryClient();
  const [state, setState] = useState<State>({ step: "idle" });
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (state.step !== "idle" && state.step !== "loading") panel.current?.focus();
  }, [state.step]);

  const look = async () => {
    setState({ step: "loading" });
    try {
      const { suggestions, nothing_new } = await suggest(localDay());
      setState(
        suggestions.length
          ? { step: "choosing", suggestions, ticked: new Set(), saving: false }
          : { step: "none", nothingNew: Boolean(nothing_new) },
      );
    } catch (err) {
      const code = ((err as ApiError).detail as { code?: string } | undefined)?.code;
      if (code === "MEMORY_OFF") setState({ step: "off" });
      else setState({ step: "error", message: "I couldn’t look through it right now. Please try again." });
    }
  };

  const keep = async () => {
    if (state.step !== "choosing") return;
    const chosen = state.suggestions.filter((_, i) => state.ticked.has(i));
    if (!chosen.length) {
      setState({ ...state, error: "Tick at least one, or choose Cancel." });
      return;
    }
    setState({ ...state, saving: true, error: undefined });
    try {
      const result = await keepChosen(chosen);
      qc.invalidateQueries({ queryKey: keys.memories });
      setState({ step: "done", saved: result.saved.length, already: result.already });
    } catch (err) {
      const message =
        (err as ApiError).status === 409
          ? "Memory is off, so nothing was kept."
          : (err as ApiError).message || "We could not keep them. Please try again.";
      setState({ ...state, saving: false, error: message });
    }
  };

  if (state.step === "idle" || state.step === "loading") {
    return (
      <button
        type="button"
        className={buttonClassName}
        disabled={state.step === "loading"}
        aria-label={ariaLabel}
        onClick={look}
      >
        {state.step === "loading" ? "Looking through it…" : label}
      </button>
    );
  }

  const close = () => setState({ step: "idle" });
  const toWhatIRemember = <Link href={MEMORIES_HREF}>Memories</Link>;

  return (
    <div className="summary-to-memories" ref={panel} tabIndex={-1} role="group" aria-label={label}>
      {state.step === "choosing" && (
        <>
          <p className="summary-to-memories-lead">Tick what you’d like me to remember:</p>
          <ul>
            {state.suggestions.map((s, i) => (
              <li key={`${s.key}-${i}`}>
                <label className="summary-memory-choice">
                  <input
                    type="checkbox"
                    checked={state.ticked.has(i)}
                    disabled={state.saving}
                    onChange={(e) => {
                      const ticked = new Set(state.ticked);
                      if (e.target.checked) ticked.add(i);
                      else ticked.delete(i);
                      setState({ ...state, ticked, error: undefined });
                    }}
                  />
                  <span>
                    {s.subject === "care_recipient" && <span className="summary-memory-about">About them: </span>}
                    {s.value}
                    {s.expires_in_days !== null && (
                      <span className="summary-memory-until"> ({keptUntil(s.expires_in_days)})</span>
                    )}
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {state.error && (
            <p className="field-error" role="alert">
              {state.error}
            </p>
          )}
          <div className="actions">
            <button type="button" className="btn btn-primary" disabled={state.saving} onClick={keep}>
              {state.saving ? "Saving…" : "Remember the ticked ones"}
            </button>
            <button type="button" className="btn" disabled={state.saving} onClick={close}>
              Cancel
            </button>
          </div>
        </>
      )}
      {state.step === "done" && (
        <>
          <p role="status">
            {state.saved > 0
              ? `${state.saved === 1 ? "1 memory" : `${state.saved} memories`} added to `
              : "Nothing new was added. "}
            {state.saved > 0 && toWhatIRemember}
            {state.saved > 0 && "."}
            {state.already.length > 0 && ` Already remembered: ${state.already.join(", ")}.`}
          </p>
          <button type="button" className="btn" onClick={close}>
            Close
          </button>
        </>
      )}
      {state.step === "none" && (
        <>
          <p role="status">{state.nothingNew ? "You haven’t written anything new since I last looked." : noneText}</p>
          <button type="button" className="btn" onClick={close}>
            Close
          </button>
        </>
      )}
      {state.step === "off" && (
        <>
          <p role="status">Memory is off, so I can’t keep anything. You can turn it on in {toWhatIRemember}.</p>
          <button type="button" className="btn" onClick={close}>
            Close
          </button>
        </>
      )}
      {state.step === "error" && (
        <>
          <p role="alert">{state.message}</p>
          <div className="actions">
            <button type="button" className="btn" onClick={look}>
              Try again
            </button>
            <button type="button" className="btn" onClick={close}>
              Close
            </button>
          </div>
        </>
      )}
    </div>
  );
}

/** "Remember from this summary", on each saved summary. */
export function SummaryToMemories({ entryId, name }: { entryId: string; name: string }) {
  return (
    <RememberFacts
      label="Remember from this summary"
      ariaLabel={`Remember from this summary: ${name}`}
      noneText="I didn’t find anything new to remember in this summary."
      suggest={(today) => api.summaryMemorySuggestions(entryId, today)}
      keep={(chosen) => api.keepSummaryMemories(entryId, chosen)}
    />
  );
}

/** "Remember something from today", after Pause here in a saved conversation. */
export function RememberFromToday({ conversationId }: { conversationId: string }) {
  return (
    <RememberFacts
      label="Remember something from today"
      noneText="I didn’t find anything new to remember from today."
      buttonClassName="btn btn-primary"
      suggest={(today) => api.conversationMemorySuggestions(conversationId, today)}
      keep={(chosen) => api.keepConversationMemories(conversationId, chosen)}
    />
  );
}
