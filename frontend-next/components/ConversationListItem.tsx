"use client";

import Link from "next/link";
import { useState } from "react";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { formatWhen } from "@/lib/dates";
import { displayTitle } from "@/lib/titles";
import type { ConversationSummary } from "@/lib/types";
import { ConversationMenu } from "./ConversationMenu";
import { LinkPending } from "./LinkPending";
import { RenameForm } from "./RenameForm";

type Props = {
  conversation: ConversationSummary;
  selected: boolean;
  onRename: (id: string, title: string) => Promise<void>;
  onDelete: (c: ConversationSummary) => void;
};

export function ConversationListItem({ conversation: c, selected, onRename, onDelete }: Props) {
  const prefetch = usePrefetchPage();
  const [editing, setEditing] = useState(false);
  const title = displayTitle(c);

  if (editing) {
    return (
      <li className="row selected">
        <RenameForm
          id={`rename-${c.id}`}
          initial={title}
          onSave={async (next) => {
            await onRename(c.id, next);
            setEditing(false);
          }}
          onCancel={() => setEditing(false)}
        />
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
        <span className="row-title">{title.replace(/(\d) (?=\p{L})|(\p{L}) (?=\d)/gu, "$1$2 ")}</span>
        {/* No message text here: anyone near the screen can read the sidebar. */}
        <span className="row-when">
          <LinkPending whilePending="Opening…">{formatWhen(c.last_message_at ?? c.updated_at)}</LinkPending>
        </span>
      </Link>
      <ConversationMenu title={title} onRename={() => setEditing(true)} onDelete={() => onDelete(c)} />
    </li>
  );
}
