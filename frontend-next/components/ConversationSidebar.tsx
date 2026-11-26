"use client";

import { LoadingLine } from "./LoadingLine";
import type { InfiniteData } from "@tanstack/react-query";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useConversations } from "@/hooks/useConversations";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { api } from "@/lib/api";
import { groupByDate } from "@/lib/dates";
import { parseDateSearch } from "@/lib/dateSearch";
import { pageQueries } from "@/lib/pageQueries";
import { getLastOpened, setLastOpened } from "@/lib/lastOpened";
import { announceNewConversation } from "@/lib/newConversation";
import { keys } from "@/lib/queryKeys";
import { foundMessage } from "@/lib/search";
import { isSettingsPath, SETTINGS_HUB } from "@/lib/settingsHub";
import type { ConversationList, ConversationSummary } from "@/lib/types";
import { dueCount, WELLBEING_HREF, wellbeingCurrent } from "@/lib/wellbeing";
import { ConversationListItem } from "./ConversationListItem";
import { LinkPending, LinkSpinner } from "./LinkPending";
import { MenuIcon, type MenuIconName } from "./MenuIcons";
import { ReportProblem } from "./ReportProblem";

/** The other pages, under the conversation list. Labels are short enough to
    sit beside an icon on one line; the pages keep their full names
    ("Saved summaries") as headings. Six tiles: two full rows, so the list
    above keeps its room. The pages set up once (About you, Your
    assistant, Text and voice, Account, Send feedback) are on Settings
    (lib/settingsHub.ts). */
const MENU: { href: string; label: string; icon: MenuIconName }[] = [
  { href: "/chat/memories", label: "Memories", icon: "memories" },
  { href: "/chat/reminders", label: "Reminders", icon: "reminders" },
  { href: "/chat/games", label: "Games", icon: "games" },
  // "Support and resources" on the page itself; one short word fits the button.
  { href: "/chat/groups", label: "Support", icon: "groups" },
  { href: "/chat/summaries", label: "Summaries", icon: "summaries" },
  // The gear: Settings as a whole, as on the Settings page; the sliders belong to Your assistant.
  { href: SETTINGS_HUB, label: "Settings", icon: "gear" },
];

/** "page" on the tile's own page; "true" on Settings while one of the pages
    it opens is shown, so the menu still says where the user is. */
function currentFor(href: string, pathname: string): "page" | "true" | undefined {
  if (pathname === href) return "page";
  // The sticker album belongs to Games: the Games tile stays highlighted.
  if (href === "/chat/games" && pathname.startsWith("/chat/games/")) return "true";
  if (href === SETTINGS_HUB && isSettingsPath(pathname)) return "true";
  return undefined;
}

const MIN_SEARCH_LENGTH = 2;
const SEARCH_DELAY_MS = 300;

export function ConversationSidebar({
  selectedId,
  reminderSlot,
}: {
  selectedId?: string;
  /** Where the due-reminder card is drawn on a phone's list (app/chat/layout.tsx). */
  reminderSlot?: (el: HTMLDivElement | null) => void;
}) {
  const qc = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const prefetch = usePrefetchPage();
  // "Find a conversation": the box's text, and the search it starts once
  // typing pauses (from 2 characters; one letter matches nearly everything).
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => {
    const text = query.trim();
    const timer = setTimeout(() => setSearch(text.length >= MIN_SEARCH_LENGTH ? text : ""), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [query]);
  const list = useConversations("active", search);
  // "Settings  Guest" until they sign in, so the option to keep their data is in view.
  const me = useQuery(pageQueries.me);
  const authConfig = useQuery(pageQueries.authConfig);
  const isGuest = me.data?.user?.account_type === "guest" && authConfig.data?.account_login_enabled === true;
  const wellbeing = useQuery(pageQueries.wellbeing);
  const checkInsDue = wellbeing.data ? dueCount(wellbeing.data.questionnaires) : 0;
  const [pendingDelete, setPendingDelete] = useState<ConversationSummary | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  const rows = list.data?.pages.flatMap((p) => p.conversations) ?? [];
  const groups = groupByDate(rows, (c) => c.last_message_at ?? c.updated_at);

  useEffect(() => {
    // Not when already open: older Chrome throws on a second showModal().
    if (pendingDelete && !dialog.current?.open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [pendingDelete]);

  const rename = async (id: string, title: string) => {
    await api.updateConversation(id, { title });
    qc.invalidateQueries({ queryKey: keys.lists });
    qc.invalidateQueries({ queryKey: keys.detail(id) });
  };

  // Every cached list, searched or not.
  const removeFromActive = (id: string) =>
    qc.setQueriesData<InfiniteData<ConversationList>>({ queryKey: keys.lists }, (data) =>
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
      {reminderSlot && <div ref={reminderSlot} />}
      <div className="sidebar-header">
        <div className="sidebar-title-row">
          <h1>Conversations</h1>
          {/* Text and voice is on Settings, but this one is one tap away: it
              is what someone who finds the text hard to read needs first. */}
          <Link
            className="btn btn-with-icon text-size-link"
            href="/chat/accessibility"
            {...prefetch("/chat/accessibility")}
            aria-current={pathname === "/chat/accessibility" ? "page" : undefined}
          >
            <LinkPending whilePending={<LinkSpinner />}>
              <span className="text-size-glyph" aria-hidden="true">
                Aa
              </span>
            </LinkPending>
            Text size
          </Link>
        </div>
        <Link
          className="btn btn-primary"
          href="/chat/new"
          // Already on /chat/new, the page starts afresh (lib/newConversation.ts).
          onClick={announceNewConversation}
          style={{ display: "grid", placeItems: "center", textDecoration: "none" }}
        >
          <LinkPending whilePending="Opening…">New conversation</LinkPending>
        </Link>
      </div>

      {actionError && (
        <p className="notice error" role="alert">
          {actionError} <ReportProblem area="conversations" />
        </p>
      )}

      {list.isPending && <LoadingLine className="sidebar-note">Loading conversations…</LoadingLine>}
      {list.isError && (
        <p className="notice error" role="alert">
          We could not load your conversations.{" "}
          <button className="btn-link" onClick={() => list.refetch()}>
            Try again
          </button>{" "}
          <ReportProblem area="conversations" />
        </p>
      )}
      <div className="conversation-search" role="search">
        <label htmlFor="conversation-search">Find a conversation</label>
        <div className="conversation-search-row">
          <input
            id="conversation-search"
            className="text-input"
            type="search"
            value={query}
            maxLength={100}
            placeholder="Word or date, e.g. 3 November"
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

      {list.isSuccess && rows.length === 0 && (
        <p className="sidebar-note" role="status">
          {!search
            ? "No conversations yet. Start a new one!"
            : parseDateSearch(search)
              ? `No conversations from “${search}”.`
              : `No conversations with “${search}”.`}
        </p>
      )}
      {search && rows.length > 0 && (
        <p className="sr-only" role="status">
          {foundMessage(rows.length, "conversation", "conversations")}
        </p>
      )}

      <div className="conversation-list">
        {groups.map((group) => (
          <section key={group.label} aria-labelledby={`group-${group.label}`}>
            <h2 className="conversation-group-heading" id={`group-${group.label}`}>
              {group.label}
            </h2>
            <ul className="conversation-group">
              {group.items.map((c) => (
                <ConversationListItem
                  key={c.id}
                  conversation={c}
                  selected={c.id === selectedId}
                  onRename={rename}
                  onDelete={setPendingDelete}
                />
              ))}
            </ul>
          </section>
        ))}
        {list.hasNextPage && (
          <div>
            <button
              className="btn"
              style={{ width: "100%" }}
              disabled={list.isFetchingNextPage}
              onClick={() => list.fetchNextPage()}
            >
              {list.isFetchingNextPage ? "Loading…" : search ? "Show more results" : "Show older conversations"}
            </button>
          </div>
        )}
      </div>

      <div className="sidebar-footer">
        {/* Wellbeing (mood and check-ins) across the whole row, above the
            six tiles, so it stands out without a seventh tile alone on a
            row; the number is how many check-ins are suggested now. */}
        <Link
          className="btn-link menu-link menu-link-wide"
          href={WELLBEING_HREF}
          {...prefetch(WELLBEING_HREF)}
          aria-current={wellbeingCurrent(pathname)}
        >
          <LinkPending whilePending={<LinkSpinner />}>
            <MenuIcon name="wellbeing" />
          </LinkPending>
          Wellbeing
          {checkInsDue > 0 && (
            <span className="menu-count">
              {checkInsDue}
              <span className="sr-only"> check-in{checkInsDue === 1 ? "" : "s"} suggested</span>
            </span>
          )}
        </Link>
        {MENU.map((item) => (
          <Link
            key={item.href}
            className="btn-link menu-link"
            href={item.href}
            {...prefetch(item.href)}
            aria-current={currentFor(item.href, pathname)}
          >
            <LinkPending whilePending={<LinkSpinner />}>
              <MenuIcon name={item.icon} />
            </LinkPending>
            {item.label}
            {item.href === SETTINGS_HUB && isGuest && <span className="menu-badge">Guest</span>}
          </Link>
        ))}
      </div>
      {/* Send feedback is on Settings too, but a problem is easier to report
          when the way to do it is always in view. A line, not a seventh tile,
          so the tiles keep their two full rows. */}
      <Link
        className="btn-link sidebar-feedback"
        href="/chat/feedback"
        {...prefetch("/chat/feedback")}
        aria-current={pathname === "/chat/feedback" ? "page" : undefined}
      >
        <LinkPending whilePending={<LinkSpinner />}>
          <MenuIcon name="feedback" />
        </LinkPending>
        Send feedback
      </Link>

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
