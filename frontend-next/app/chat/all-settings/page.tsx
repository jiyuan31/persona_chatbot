"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { BackLink } from "@/components/BackLink";
import { LinkPending, LinkSpinner } from "@/components/LinkPending";
import { MenuIcon } from "@/components/MenuIcons";
import { usePrefetchPage } from "@/hooks/usePrefetchPage";
import { pageQueries } from "@/lib/pageQueries";
import { SETTINGS_SECTIONS } from "@/lib/settingsHub";

/** The sidebar's Settings tile: the pages set up once and changed now and then. */
export default function SettingsHubPage() {
  const heading = useRef<HTMLHeadingElement>(null);
  const prefetch = usePrefetchPage();
  // "Guest" on Account, as on the Settings tile, until they sign in.
  const me = useQuery(pageQueries.me);
  const authConfig = useQuery(pageQueries.authConfig);
  const isGuest = me.data?.user?.account_type === "guest" && authConfig.data?.account_login_enabled === true;

  useEffect(() => heading.current?.focus(), []);

  return (
    <>
      <header className="panel-header">
        <BackLink />
        <h2 ref={heading} tabIndex={-1}>
          Settings
        </h2>
      </header>
      <div className="messages settings-hub">
        {SETTINGS_SECTIONS.map((section) => (
          // Each group in the box style of the other pages: grey (settings),
          // on a light grey so the white rows stand out like list items.
          <section
            key={section.heading}
            aria-labelledby={`hub-${section.heading}`}
            className="memory-group memory-group-hub"
          >
            <div className="memory-group-title settings-hub-head">
              <span className="memory-group-icon" aria-hidden="true">
                <MenuIcon name={section.icon} />
              </span>
              <div>
                <h3 id={`hub-${section.heading}`}>{section.heading}</h3>
                <p className="memory-group-sub">{section.summary}</p>
              </div>
            </div>
            <ul className="settings-hub-list">
              {section.pages.map((page) => (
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
          </section>
        ))}
      </div>
    </>
  );
}
