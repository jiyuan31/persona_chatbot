"use client";

import { LoadingLine } from "@/components/LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { MenuIcon } from "@/components/MenuIcons";
import { api, ApiError } from "@/lib/api";
import { formatWhen } from "@/lib/dates";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import { foundMessage, matchingSummaries } from "@/lib/search";
import type { JournalEntry } from "@/lib/types";
import { ReportProblem } from "@/components/ReportProblem";
import { HistoryTabs } from "@/components/HistoryTabs";
import { SummaryToMemories } from "@/components/SummaryToMemories";
import { SummaryText } from "@/components/SummaryText";
import { focusSoon, headingNear } from "@/lib/focus";

/** Reflections and conversation summaries the user chose to keep. Nothing appears here automatically. */
export default function JournalPage() {
  const qc = useQueryClient();
  const journal = useQuery(pageQueries.journal);
  const [announcement, setAnnouncement] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);

  // "Find a summary": filters this page as you type. The whole list (at
  // most 200) is already loaded, so no request is needed.
  const [query, setQuery] = useState("");
  const entries = journal.data?.entries ?? [];
  const shown = matchingSummaries(entries, query);
  const searching = query.trim() !== "";

  const remove = async (entry: JournalEntry) => {
    setNotice(null);
    // The row goes, and its buttons with it: to "Your saved summaries".
    const back = headingNear(document.activeElement);
    try {
      await api.deleteJournalEntry(entry.id);
      qc.setQueryData<{ entries: JournalEntry[] }>(keys.journal, (d) =>
        d ? { entries: d.entries.filter((e) => e.id !== entry.id) } : d,
      );
      setAnnouncement("Summary deleted.");
      focusSoon(back, heading.current);
    } catch {
      setNotice("We could not delete that entry. Please try again.");
    }
  };

  const edit = async (entry: JournalEntry, changes: { title: string; summary: string }) => {
    const saved = await api.updateJournalEntry(entry.id, changes);
    qc.setQueryData<{ entries: JournalEntry[] }>(keys.journal, (d) =>
      d
        ? { entries: d.entries.map((e) => (e.id === entry.id ? { ...e, title: saved.title, summary: saved.summary } : e)) }
        : d,
    );
    setAnnouncement("Changes saved.");
  };

  return (
    <>
      {/* The tab above (ChatTopBar) shows where you are; the heading is for
          screen readers, and where focus lands on arrival. A title bar here
          repeated the tab's name. */}
      <h2 ref={heading} tabIndex={-1} className="sr-only">
        Summaries
      </h2>

      {notice && (
        <p className="notice error" role="alert">
          {notice} <ReportProblem area="summaries" />
        </p>
      )}

      <div className="messages memories">
        <HistoryTabs current="summaries" />
        {/* One list, in the Memories box style: blue, like the user's own memories and reminders. */}
        <section aria-labelledby="summary-list-title" className="memory-group memory-group-summaries">
          <div className="memory-group-title summary-box-head">
            <span className="memory-group-icon" aria-hidden="true">
              <MenuIcon name="summaries" />
            </span>
            <div>
              <h3 id="summary-list-title">Your saved summaries</h3>
              <p className="memory-group-sub">Reflections and conversation summaries you chose to keep.</p>
            </div>
          </div>
          <p className="summary-how">
            To add one, tap <em>Save summary</em> under a reply, or <em>Pause here</em> when you’re finished.
            Highlighted words in quotation marks are your own; the rest was written by the assistant.
          </p>
          {journal.isPending && <LoadingLine className="empty">Loading your saved summaries…</LoadingLine>}
          {journal.isError && (
            <div className="empty" role="alert">
              <p>We could not load your saved summaries. <ReportProblem area="summaries" /></p>
              <button className="btn btn-primary" onClick={() => journal.refetch()}>
                Try again
              </button>
            </div>
          )}
          {journal.data && entries.length === 0 && <p>You have no saved summaries yet.</p>}
          {entries.length > 0 && (
            <div className="conversation-search summary-search" role="search">
              <label htmlFor="summary-search">Find a summary</label>
              <div className="conversation-search-row">
                <input
                  id="summary-search"
                  className="text-input"
                  type="search"
                  value={query}
                  maxLength={100}
                  placeholder="A word in its title or summary"
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => e.key === "Escape" && setQuery("")}
                />
                {query && (
                  <button type="button" className="btn" onClick={() => setQuery("")}>
                    Clear
                  </button>
                )}
              </div>
            </div>
          )}
          {searching && (
            <p className={shown.length ? "sr-only" : undefined} role="status">
              {shown.length
                ? foundMessage(shown.length, "saved summary", "saved summaries")
                : `No saved summaries with “${query.trim()}”.`}
            </p>
          )}
          {shown.length > 0 && (
            <ul className="memory-list">
              {shown.map((entry) => (
                <JournalRow key={entry.id} entry={entry} onEdit={edit} onDelete={remove} />
              ))}
            </ul>
          )}
        </section>
      </div>
      <LiveAnnouncer message={announcement} />
    </>
  );
}

function JournalRow({
  entry,
  onEdit,
  onDelete,
}: {
  entry: JournalEntry;
  onEdit: (e: JournalEntry, changes: { title: string; summary: string }) => Promise<void>;
  onDelete: (e: JournalEntry) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const name = entry.title || "Reflection";

  // Edit: the name and the summary text together. The saved conversation is
  // never editable. An entry that also kept the conversation may be left
  // without a summary; a summary-only entry may not.
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const startEditing = () => {
    setTitle(name);
    setSummary(entry.summary ?? "");
    setError(null);
    setEditing(true);
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const changes = { title: title.trim(), summary: summary.trim() };
    if (!changes.title) {
      setError("Please enter a name.");
      return;
    }
    if (!changes.summary && entry.kind === "summary") {
      setError("Please write the summary, or delete this entry instead.");
      return;
    }
    setSaving(true);
    try {
      await onEdit(entry, changes);
      setEditing(false);
    } catch (err) {
      setError((err as ApiError).message || "We could not save your changes. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  if (editing) {
    return (
      <li className="memory-row journal-entry">
        <form
          className="summary-edit-form"
          aria-label={`Edit: ${name}`}
          onSubmit={save}
          onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
        >
          <label htmlFor={`summary-name-${entry.id}`}>Name</label>
          <input
            id={`summary-name-${entry.id}`}
            className="text-input"
            value={title}
            maxLength={200}
            autoFocus
            onChange={(e) => setTitle(e.target.value)}
          />
          <label htmlFor={`summary-text-${entry.id}`}>Summary</label>
          <textarea
            id={`summary-text-${entry.id}`}
            className="text-input"
            rows={6}
            value={summary}
            maxLength={4000}
            onChange={(e) => setSummary(e.target.value)}
          />
          {error && (
            <span className="field-error" role="alert">
              {error}
            </span>
          )}
          <div className="actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving…" : "Save"}
            </button>
            <button type="button" className="btn" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </form>
        {entry.transcript && (
          <details>
            <summary className="toggle-pill">
            Show the whole conversation
            <MenuIcon name="chevron" className="toggle-chevron" />
          </summary>
            <div className="journal-transcript">{entry.transcript}</div>
          </details>
        )}
      </li>
    );
  }

  return (
    <li className="memory-row journal-entry">
      <h3>{name}</h3>
      <p className="row-when">{formatWhen(entry.created_at)}</p>
      {entry.summary && (
        <p>
          <SummaryText text={entry.summary} />
        </p>
      )}
      {entry.transcript && (
        <details>
          <summary className="toggle-pill">
            Show the whole conversation
            <MenuIcon name="chevron" className="toggle-chevron" />
          </summary>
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
              aria-label={`New chat from this summary: ${name}`}
            >
              New chat from this summary
            </Link>
          )}
          {entry.summary && <SummaryToMemories entryId={entry.id} name={name} />}
          <button className="btn" aria-label={`Edit: ${name}`} onClick={startEditing}>
            Edit
          </button>
          <button className="btn" aria-label={`Delete: ${name}`} onClick={() => setConfirming(true)}>
            Delete
          </button>
        </div>
      )}
    </li>
  );
}
