"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { formatReviewed } from "@/lib/grounding";
import {
  FILTER_OPTIONS,
  FORUM_NOTE,
  REDDIT_NOTE,
  cardFacts,
  filterGroups,
  isReddit,
  splitReddit,
  shortArea,
  safeWebsite,
  splitForums,
  telHref,
  type GroupFilter,
} from "@/lib/groups";
import { pageQueries } from "@/lib/pageQueries";
import type { CommunityGroup } from "@/lib/types";
import { BackLink } from "@/components/BackLink";
import { ReportProblem } from "@/components/ReportProblem";

/** Real groups run by other organizations, checked by a person (backend/community). Nothing is shared with them. */
export default function GroupsPage() {
  const groups = useQuery(pageQueries.groups);
  const [filter, setFilter] = useState<GroupFilter>("all");
  const [announcement, setAnnouncement] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);

  const shown = groups.data ? filterGroups(groups.data.groups, filter) : [];
  const { led, forums } = splitForums(shown);
  const { boards, reddit } = splitReddit(forums);

  const choose = (value: GroupFilter) => {
    setFilter(value);
    if (groups.data) {
      const count = filterGroups(groups.data.groups, value).length;
      const groupsWord = `${count} ${count === 1 ? "group" : "groups"}`;
      const label = FILTER_OPTIONS.find((option) => option.value === value)?.label;
      setAnnouncement(value === "all" ? `Showing everything: ${groupsWord}.` : `${label}: ${groupsWord}.`);
    }
  };

  return (
    <>
      <header className="panel-header">
        <BackLink />
        <h2 ref={heading} tabIndex={-1}>
          Find a group
        </h2>
      </header>

      <div className="messages memories groups">
        <p>
          Places to meet or talk with other people, including other caregivers. They are run by other organizations,
          and we don&apos;t tell them anything about you.
        </p>

        {groups.isPending && <p className="empty">Loading groups…</p>}
        {groups.isError && (
          <div className="empty" role="alert">
            <p>We could not load the groups. <ReportProblem area="groups" /></p>
            <button className="btn btn-primary" onClick={() => groups.refetch()}>
              Try again
            </button>
          </div>
        )}
        {groups.data && groups.data.groups.length === 0 && (
          <p>
            No groups have been checked for your country yet. If you haven&apos;t chosen your country, you can add it
            on <Link href="/chat/profile">About you</Link>.
          </p>
        )}
        {groups.data && groups.data.groups.length > 0 && (
          <>
            <div className="group-filter">
              <label htmlFor="group-filter">Show</label>
              <select
                id="group-filter"
                className="text-input"
                value={filter}
                onChange={(e) => choose(e.target.value as GroupFilter)}
              >
                {FILTER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
            {shown.length === 0 && <p>No groups of this kind yet.</p>}
            {led.length > 0 && (
              <section aria-labelledby="led-groups">
                <h3 id="led-groups">Groups and phone lines</h3>
                <ul className="memory-list group-list">
                  {led.map((group) => (
                    <GroupCard key={group.id} group={group} />
                  ))}
                </ul>
              </section>
            )}
            {forums.length > 0 && (
              <section aria-labelledby="forums" className="group-section">
                <h3 id="forums">Message boards</h3>
                <p>
                  Places to post and read messages from other people, at any time. Most need an account. {FORUM_NOTE}
                </p>
                {/* Next to the message boards, where strangers can message the user. */}
                <StayingSafe headingLevel={4} />
                {boards.length > 0 && (
                  <ul className="memory-list group-list">
                    {boards.map((group) => (
                      <GroupCard key={group.id} group={group} />
                    ))}
                  </ul>
                )}
                {reddit.length > 0 && (
                  // Laid out like a card: a title, the note on how Reddit works (always
                  // shown), then a link-style toggle like "More details" for the list.
                  <div className="group-subsection">
                    <p className="group-reddit-title">Message boards on Reddit</p>
                    <p>{REDDIT_NOTE}</p>
                    {/* Closed by default to keep the page short; opened by itself once the
                        user picks a Show option, so filtered results are never hidden.
                        key: a new choice starts it open or closed again. */}
                    <details key={filter} className="group-reddit" open={filter !== "all"}>
                      <summary>
                        {/* Visible cue only; screen readers already announce expanded/collapsed. */}
                        <span aria-hidden="true" className="group-more-arrow" />
                        <span className="when-closed">Show {reddit.length} communities</span>
                        <span className="when-open">Hide them</span>
                      </summary>
                      <ul className="memory-list group-list">
                        {reddit.map((group) => (
                          <GroupCard key={group.id} group={group} />
                        ))}
                      </ul>
                    </details>
                  </div>
                )}
              </section>
            )}
            {/* With no message boards shown, the advice still applies to every group. */}
            {forums.length === 0 && shown.length > 0 && <StayingSafe headingLevel={3} />}
          </>
        )}
      </div>
      <LiveAnnouncer message={announcement} />
    </>
  );
}

function StayingSafe({ headingLevel }: { headingLevel: 3 | 4 }) {
  const Heading = headingLevel === 4 ? "h4" : "h3";
  return (
    <section className="memory-setting group-safety">
      <Heading>Staying safe</Heading>
      <p>
        A real group will never ask you to send money, buy gift cards or give your bank details. On a message board,
        be careful with anyone who asks to chat privately or on another app, or who quickly becomes very friendly. If
        anyone asks for money, stop and talk to someone you trust.
      </p>
    </section>
  );
}

/** Short by default: what it is, one line of facts and one main button. The rest is under "More details". */
function GroupCard({ group }: { group: CommunityGroup }) {
  const tel = telHref(group.phone);
  const website = safeWebsite(group.website);
  const checked = formatReviewed(group.reviewed_at);
  // Reddit cards leave out what is the same for every one of them (facts line,
  // who runs it, how to join): the note above them says it once.
  const reddit = isReddit(group);
  const websiteLink = (className: string) =>
    website && (
      <a className={className} href={website} target="_blank" rel="noopener noreferrer">
        {reddit ? "Open on Reddit" : "Visit their website"}
        <span className="sr-only"> (opens in a new tab)</span>
      </a>
    );
  return (
    <li className="memory-row group-card">
      <h4>{group.name}</h4>
      <p>{group.description}</p>
      {!reddit && <p className="group-facts-line">{cardFacts(group).join(" · ")}</p>}
      {/* One main action: call when there is a number, otherwise the website. */}
      <div className="group-actions">
        {tel ? (
          <a className="btn btn-primary" href={tel}>
            Call {group.phone}
          </a>
        ) : (
          websiteLink("btn btn-primary")
        )}
      </div>
      <details className="group-more">
        <summary>
          {/* Visible cue only; screen readers already announce expanded/collapsed. */}
          <span aria-hidden="true" className="group-more-arrow" />
          More details
        </summary>
        <dl className="group-facts">
          {!reddit && (
            <>
              <dt>Run by</dt>
              <dd>{group.organization}</dd>
            </>
          )}
          {shortArea(group.area) !== group.area && (
            <>
              <dt>Where</dt>
              <dd>{group.area}</dd>
            </>
          )}
          {group.eligibility && (
            <>
              <dt>Who can join</dt>
              <dd>{group.eligibility}</dd>
            </>
          )}
          {group.hours && (
            <>
              <dt>When</dt>
              <dd>{group.hours}</dd>
            </>
          )}
          {!reddit && (
            <>
              <dt>How to join</dt>
              <dd>{group.how_to_join}</dd>
            </>
          )}
        </dl>
        {tel && websiteLink("btn")}
        {checked && <p>Details checked {checked}. Please check with them before you go.</p>}
      </details>
    </li>
  );
}
