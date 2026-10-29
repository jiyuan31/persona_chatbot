"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { api } from "@/lib/api";
import { formatWhen } from "@/lib/dates";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { JournalEntry } from "@/lib/types";

/** Reflections and conversation summaries the user chose to keep. Nothing appears here automatically. */
export default function JournalPage() {
  const qc = useQueryClient();
  const journal = useQuery(pageQueries.journal);
  const [announcement, setAnnouncement] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);

  const remove = async (entry: JournalEntry) => {
    setNotice(null);
    try {
      await api.deleteJournalEntry(entry.id);
      qc.setQueryData<{ entries: JournalEntry[] }>(keys.journal, (d) =>
        d ? { entries: d.entries.filter((e) => e.id !== entry.id) } : d,
      );
      setAnnouncement("Summary deleted.");
    } catch {
      setNotice("We could not delete that entry. Please try again.");
    }
  };

  return (
    <>
      <header className="panel-header">
        <Link className="btn back-link" href="/chat">
          ← Conversations
        </Link>
        <h2 ref={heading} tabIndex={-1}>
          Saved summaries
        </h2>
      </header>

      {notice && (
        <p className="notice error" role="alert">
          {notice}
        </p>
      )}

      <div className="messages memories">
        <p>
          Reflections and conversation summaries you chose to keep. To add one, choose{" "}
          <em>Summarize and choose what to keep</em> in any conversation.
        </p>
        {journal.isPending && <p className="empty">Loading your saved summaries…</p>}
        {journal.isError && (
          <div className="empty" role="alert">
            <p>We could not load your saved summaries.</p>
            <button className="btn btn-primary" onClick={() => journal.refetch()}>
              Try again
            </button>
          </div>
        )}
        {journal.data && journal.data.entries.length === 0 && <p>You have no saved summaries yet.</p>}
        {journal.data && journal.data.entries.length > 0 && (
          <ul className="memory-list">
            {journal.data.entries.map((entry) => (
              <JournalRow key={entry.id} entry={entry} onDelete={remove} />
            ))}
          </ul>
        )}
      </div>
      <LiveAnnouncer message={announcement} />
    </>
  );
}

function JournalRow({ entry, onDelete }: { entry: JournalEntry; onDelete: (e: JournalEntry) => void }) {
  const [confirming, setConfirming] = useState(false);
  return (
    <li className="memory-row journal-entry">
      <h3>{entry.title || "Reflection"}</h3>
      <p className="row-when">{formatWhen(entry.created_at)}</p>
      {entry.summary && <p>{entry.summary}</p>}
      {entry.transcript && (
        <details>
          <summary>Show the whole conversation</summary>
          <div className="journal-transcript">{entry.transcript}</div>
        </details>
      )}
      {confirming ? (
        <div className="actions" role="group" aria-label="Delete this entry?">
          <span>Delete this entry? This cannot be undone.</span>
          <button className="btn btn-danger" onClick={() => onDelete(entry)}>
            Yes, delete it
          </button>
          <button className="btn" autoFocus onClick={() => setConfirming(false)}>
            Keep it
          </button>
        </div>
      ) : (
        <div className="actions">
          {entry.summary && (
            <Link
              className="btn"
              href={`/chat/new?from=${encodeURIComponent(entry.id)}`}
              aria-label={`Continue from this summary: ${entry.title || "Reflection"}`}
            >
              Continue from this summary
            </Link>
          )}
          <button className="btn" aria-label={`Delete: ${entry.title || "Reflection"}`} onClick={() => setConfirming(true)}>
            Delete
          </button>
        </div>
      )}
    </li>
  );
}
