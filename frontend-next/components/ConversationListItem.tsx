"use client";

import Link from "next/link";
import { useState } from "react";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { formatWhen } from "@/lib/dates";
import type { ConversationSummary } from "@/lib/types";
import { ConversationMenu } from "./ConversationMenu";

type Props = {
  conversation: ConversationSummary;
  selected: boolean;
  /** Archived rows have no menu; they open read-only and can be restored. */
  showMenu: boolean;
  onRename: (id: string, title: string) => Promise<void>;
  onArchive: (c: ConversationSummary) => void;
  onDelete: (c: ConversationSummary) => void;
};

export const displayTitle = (title: string | null) => title?.trim() || "New conversation";

export function ConversationListItem({
  conversation: c,
  selected,
  showMenu,
  onRename,
  onArchive,
  onDelete,
}: Props) {
  const prefetch = usePrefetchPage();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const title = displayTitle(c.title);

  if (editing) {
    const save = async (e: React.FormEvent) => {
      e.preventDefault();
      if (!draft.trim()) {
        setError("Please enter a title.");
        return;
      }
      try {
        await onRename(c.id, draft.trim());
        setEditing(false);
      } catch {
        setError("We could not rename this conversation. Please try again.");
      }
    };
    return (
      <li className="row selected">
        <form className="rename-form" onSubmit={save}>
          <label htmlFor={`rename-${c.id}`}>New title</label>
          <input
            id={`rename-${c.id}`}
            value={draft}
            maxLength={200}
            autoFocus
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
          />
          {error && <span role="alert">{error}</span>}
          <div className="actions">
            <button type="submit" className="btn btn-primary">
              Save
            </button>
            <button type="button" className="btn" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </form>
      </li>
    );
  }

  return (
    <li className={selected ? "row selected" : "row"}>
      <Link
        className="row-link"
        href={`/chat/${c.id}`}
        aria-current={selected ? "page" : undefined}
        {...prefetch(`/chat/${c.id}`)}
      >
        <span className="row-title">{title}</span>
        <span className="row-preview">{c.preview ?? "No messages yet"}</span>
        <span className="row-when">{formatWhen(c.last_message_at ?? c.updated_at)}</span>
      </Link>
      {showMenu && (
        <ConversationMenu
          title={title}
          onRename={() => {
            setDraft(c.title ?? "");
            setError(null);
            setEditing(true);
          }}
          onArchive={() => onArchive(c)}
          onDelete={() => onDelete(c)}
        />
      )}
    </li>
  );
}
