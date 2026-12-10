"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { LinkPending, LinkSpinner } from "@/components/LinkPending";
import { MenuIcon } from "@/components/MenuIcons";
import { TextSizeQuick } from "@/components/TextSizeQuick";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { pageQueries } from "@/lib/pageQueries";
import { canSignIn } from "@/lib/signIn";
import { SETTINGS_ELSEWHERE, SETTINGS_FEEDBACK, SETTINGS_PAGES, type SettingsPage } from "@/lib/settingsHub";

/** The sidebar's Settings tile: the pages set up once and changed now and then. */
export default function SettingsHubPage() {
  const heading = useRef<HTMLHeadingElement>(null);
  const prefetch = usePrefetchPage();
  // "Guest" on Account, as on the Settings tile, until they sign in.
  const me = useQuery(pageQueries.me);
  const authConfig = useQuery(pageQueries.authConfig);
  const isGuest = me.data?.user?.account_type === "guest" && canSignIn(authConfig.data);

  useEffect(() => heading.current?.focus(), []);

  return (
    <>
      <header className="panel-header">
        <h2 ref={heading} tabIndex={-1}>
          Settings
        </h2>
      </header>
      <div className="messages settings-hub">
        {/* First: the setting someone who finds the text hard to read needs. */}
        <TextSizeQuick />
        {/* No box around the rows: they are boxes already, and without it the
            whole list fits on one screen even beside the menu. */}
        <section aria-labelledby="hub-settings" className="settings-hub-group">
          <h3 id="hub-settings" className="settings-hub-heading">
            Your settings
          </h3>
          <HubList pages={SETTINGS_PAGES} isGuest={isGuest} prefetch={prefetch} />
          <h3 id="hub-elsewhere" className="settings-hub-heading settings-hub-subheading">
            With the pages they control
          </h3>
          <HubList pages={SETTINGS_ELSEWHERE} isGuest={isGuest} prefetch={prefetch} />
        </section>
        <Link className="settings-hub-feedback" href={SETTINGS_FEEDBACK.href} {...prefetch(SETTINGS_FEEDBACK.href)}>
          <MenuIcon name={SETTINGS_FEEDBACK.icon} />
          {SETTINGS_FEEDBACK.title}
        </Link>
      </div>
    </>
  );
}

function HubList({
  pages,
  isGuest,
  prefetch,
}: {
  pages: SettingsPage[];
  isGuest: boolean;
  prefetch: ReturnType<typeof usePrefetchPage>;
}) {
  return (
    <ul className="settings-hub-list">
      {pages.map((page) => (
        <li key={page.href}>
          <Link className="settings-hub-row" href={page.href} {...prefetch(page.href)}>
            <LinkPending whilePending={<LinkSpinner />}>
              <MenuIcon name={page.icon} />
            </LinkPending>
            <span className="settings-hub-text">
              <span className="settings-hub-title">
                {page.title}
                {page.href === "/chat/account" && isGuest && <span className="settings-hub-badge">Guest</span>}
              </span>
              <span className="settings-hub-description">{page.description}</span>
            </span>
            <span className="settings-hub-arrow" aria-hidden="true">
              <MenuIcon name="forward" />
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
