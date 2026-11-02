"use client";

import Link from "next/link";
import { useState } from "react";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { formatWhen } from "@/lib/dates";
import { displayTitle } from "@/lib/titles";
import type { ConversationSummary } from "@/lib/types";
import { ConversationMenu } from "./ConversationMenu";
import { LinkPending } from "./LinkPending";

type Props = {
  conversation: ConversationSummary;
  selected: boolean;
  onRename: (id: string, title: string) => Promise<void>;
  onDelete: (c: ConversationSummary) => void;
};

export function ConversationListItem({ conversation: c, selected, onRename, onDelete }: Props) {
  const prefetch = usePrefetchPage();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const title = displayTitle(c);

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
        {/* Number and word stay on one line: "31 October", never "31" then "October". */}
        <span className="row-title">{title.replace(/(\d) (?=\p{L})|(\p{L}) (?=\d)/gu, "$1$2 ")}</span>
        {/* No message text here: anyone near the screen can read the sidebar. */}
        <span className="row-when">
          <LinkPending whilePending="Opening…">{formatWhen(c.last_message_at ?? c.updated_at)}</LinkPending>
        </span>
      </Link>
      <ConversationMenu
        title={title}
        onRename={() => {
          setDraft(c.title ?? "");
          setError(null);
          setEditing(true);
        }}
        onDelete={() => onDelete(c)}
      />
    </li>
  );
}
