"use client";

import type { InfiniteData } from "@tanstack/react-query";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useConversations } from "@/hooks/useConversations";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { api } from "@/lib/api";
import { getLastOpened, setLastOpened } from "@/lib/lastOpened";
import { keys } from "@/lib/queryKeys";
import type { ConversationList, ConversationSummary } from "@/lib/types";
import { ConversationListItem } from "./ConversationListItem";

export function ConversationSidebar({ selectedId }: { selectedId?: string }) {
  const qc = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const prefetch = usePrefetchPage();
  const list = useConversations();
  const [pendingDelete, setPendingDelete] = useState<ConversationSummary | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  const rows = list.data?.pages.flatMap((p) => p.conversations) ?? [];

  useEffect(() => {
    if (pendingDelete) dialog.current?.showModal();
    else dialog.current?.close();
  }, [pendingDelete]);

  const rename = async (id: string, title: string) => {
    await api.updateConversation(id, { title });
    qc.invalidateQueries({ queryKey: keys.lists });
    qc.invalidateQueries({ queryKey: keys.detail(id) });
  };

  const removeFromActive = (id: string) =>
    qc.setQueryData<InfiniteData<ConversationList>>(keys.list("active"), (data) =>
      data && {
        ...data,
        pages: data.pages.map((p) => ({
          ...p,
          conversations: p.conversations.filter((c) => c.id !== id),
        })),
      },
    );

  // /chat reopens the last-opened conversation; it must not bounce back here.
  const forget = (id: string) => {
    if (getLastOpened() === id) setLastOpened(null);
  };

  const confirmDelete = async () => {
    const c = pendingDelete;
    if (!c) return;
    setPendingDelete(null);
    setActionError(null);
    removeFromActive(c.id);
    forget(c.id);
    try {
      await api.deleteConversation(c.id);
    } catch {
      setActionError("We could not delete this conversation. Please try again.");
      return;
    } finally {
      qc.removeQueries({ queryKey: keys.detail(c.id) });
      qc.invalidateQueries({ queryKey: keys.lists });
    }
    if (c.id === selectedId) router.push("/chat");
  };

  return (
    <nav className="sidebar" aria-label="Conversations">
      <div className="sidebar-header">
        <h1>Conversations</h1>
        <Link className="btn btn-primary" href="/chat/new" style={{ display: "grid", placeItems: "center", textDecoration: "none" }}>
          New conversation
        </Link>
      </div>

      {actionError && (
        <p className="notice error" role="alert">
          {actionError}
        </p>
      )}

      {list.isPending && <p className="notice">Loading conversations…</p>}
      {list.isError && (
        <p className="notice error" role="alert">
          We could not load your conversations.{" "}
          <button className="btn-link" onClick={() => list.refetch()}>
            Try again
          </button>
        </p>
      )}
      {list.isSuccess && rows.length === 0 && (
        <p className="notice">No conversations yet. Start a new one!</p>
      )}

      <ul className="conversation-list">
        {rows.map((c) => (
          <ConversationListItem
            key={c.id}
            conversation={c}
            selected={c.id === selectedId}
            onRename={rename}
            onDelete={setPendingDelete}
          />
        ))}
        {list.hasNextPage && (
          <li>
            <button
              className="btn"
              style={{ width: "100%" }}
              disabled={list.isFetchingNextPage}
              onClick={() => list.fetchNextPage()}
            >
              {list.isFetchingNextPage ? "Loading…" : "Show older conversations"}
            </button>
          </li>
        )}
      </ul>

      <div className="sidebar-footer">
          <Link
            className="btn-link"
            href="/chat/memories"
            {...prefetch("/chat/memories")}
            aria-current={pathname === "/chat/memories" ? "page" : undefined}
          >
            Memories
          </Link>
          <Link
            className="btn-link"
            href="/chat/groups"
            {...prefetch("/chat/groups")}
            aria-current={pathname === "/chat/groups" ? "page" : undefined}
          >
            Find a group
          </Link>
          <Link
            className="btn-link"
            href="/chat/summaries"
            {...prefetch("/chat/summaries")}
            aria-current={pathname === "/chat/summaries" ? "page" : undefined}
          >
            Saved summaries
          </Link>
          <Link
            className="btn-link"
            href="/chat/profile"
            {...prefetch("/chat/profile")}
            aria-current={pathname === "/chat/profile" ? "page" : undefined}
          >
            About you
          </Link>
          <Link
            className="btn-link"
            href="/chat/settings"
            {...prefetch("/chat/settings")}
            aria-current={pathname === "/chat/settings" ? "page" : undefined}
          >
            Assistant settings
          </Link>
          <Link
            className="btn-link"
            href="/chat/account"
            {...prefetch("/chat/account")}
            aria-current={pathname === "/chat/account" ? "page" : undefined}
          >
            Account
          </Link>
      </div>

      <dialog ref={dialog} aria-labelledby="delete-title" onClose={() => setPendingDelete(null)}>
        <h2 id="delete-title">Delete this conversation?</h2>
        <p>
          This cannot be undone. Things you asked me to remember are kept, and you can manage them in Memories. Summaries you saved stay in Saved summaries.
        </p>
        <div className="actions">
          <button className="btn" onClick={() => setPendingDelete(null)} autoFocus>
            Cancel
          </button>
          <button className="btn btn-danger" onClick={confirmDelete}>
            Delete
          </button>
        </div>
      </dialog>
    </nav>
  );
}
