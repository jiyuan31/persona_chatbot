"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { CHECK_IN_HREF, NAV_ITEMS, navCurrent } from "@/lib/appNav";
import { getLastOpened } from "@/lib/lastOpened";
import { pageQueries } from "@/lib/pageQueries";
import { dueCount } from "@/lib/wellbeing";
import { AccountCorner } from "./AccountCorner";
import { LinkPending, LinkSpinner } from "./LinkPending";
import { MenuIcon } from "./MenuIcons";

/** The main menu (lib/appNav.ts): a column on the left, a bar along the bottom of a phone. */
export function AppNav() {
  const pathname = usePathname();
  const prefetch = usePrefetchPage();
  // How many check-in questionnaires are suggested now, on Check-in.
  const wellbeing = useQuery(pageQueries.wellbeing);
  const checkInsDue = wellbeing.data
    ? dueCount(wellbeing.data.questionnaires)
    : 0;
  // Chat goes straight to the conversation last opened on this device (as
  // the Current conversation tab does), or the start screen: through /chat
  // it was two page changes, with "Opening your conversation…" between.
  // Read after mounting (storage is not there on the server).
  const [chatHref, setChatHref] = useState("/chat");
  useEffect(() => {
    const last = getLastOpened();
    setChatHref(last ? `/chat/${last}` : "/chat/new");
  }, [pathname]);

  return (
    <nav className="app-nav" aria-label="Main menu">
      <ul className="app-nav-list">
        {NAV_ITEMS.map((item) => {
          const href = item.href === "/chat" ? chatHref : item.href;
          return (
            <li key={item.href}>
              <Link
                className="app-nav-link"
                href={href}
                {...prefetch(href)}
                aria-current={navCurrent(item, pathname)}
              >
                <LinkPending whilePending={<LinkSpinner />}>
                  <MenuIcon name={item.icon} />
                </LinkPending>
                <span className="app-nav-label">{item.label}</span>
                <span className="app-nav-short" aria-hidden="true">
                  {item.short}
                </span>
                {item.href === CHECK_IN_HREF && checkInsDue > 0 && (
                  // "2 ready", not a bare "2": alone it read as two messages or
                  // alerts. The same word as the card on Check-in ("2 short
                  // questionnaires are ready"). A phone has room for the number only.
                  <span className="menu-count">
                    {checkInsDue}
                    <span className="menu-count-word" aria-hidden="true">
                      ready
                    </span>
                    <span className="sr-only">
                      {" "}
                      questionnaire{checkInsDue === 1 ? "" : "s"} ready
                    </span>
                  </span>
                )}
                {/* No "Guest" badge on Settings: the account corner below says it,
                  with Sign in (and phones hide menu badges for room). */}
              </Link>
            </li>
          );
        })}
      </ul>
      <AccountCorner />
    </nav>
  );
}
