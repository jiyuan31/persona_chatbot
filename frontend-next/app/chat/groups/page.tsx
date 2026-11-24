"use client";

import { LoadingLine } from "@/components/LoadingLine";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { isCaregiver } from "@/lib/caregiving";
import { formatReviewed } from "@/lib/grounding";
import {
  LOCATION_SETTING_HASH,
  REDDIT_NOTE,
  SHORT_LIST,
  SUPPORT_PAGE_TITLE,
  cardFacts,
  isReddit,
  profileCity,
  shortArea,
  safeWebsite,
  siteName,
  splitDescription,
  splitReddit,
  supportSections,
  telHref,
  type SupportSectionId,
} from "@/lib/groups";
import { pageQueries } from "@/lib/pageQueries";
import { urgentHelp } from "@/lib/safetyNote";
import type { BrowseArticle, CommunityGroup } from "@/lib/types";
import { BackLink } from "@/components/BackLink";
import { MenuIcon } from "@/components/MenuIcons";
import { ReportProblem } from "@/components/ReportProblem";

/**
 * Support and resources: help from outside the app, by what the person needs
 * (CareMirror, Shi et al. 2026, Fig. 2d). Groups run by other organizations
 * and approved articles, all checked by a person (backend/community,
 * backend/knowledge/browse.py). Nothing about the user is shared with them.
 */
export default function GroupsPage() {
  const groups = useQuery(pageQueries.groups);
  const articles = useQuery(pageQueries.articles);
  const profile = useQuery(pageQueries.profile);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);

  const caregiver = isCaregiver(profile.data?.values);
  const sections = supportSections(groups.data?.groups ?? [], articles.data?.articles ?? [], caregiver);
  const { boards, reddit } = splitReddit(sections.communities);
  const breakCount = sections.breakArticles.length + sections.breakGroups.length;
  // One "checked" date under the heading instead of on every guide, when they all share it.
  const learnDates = sections.learn.map((a) => formatReviewed(a.reviewed_at));
  const learnChecked = learnDates.length > 0 && learnDates.every((d) => d && d === learnDates[0]) ? learnDates[0] : null;

  return (
    <>
      <header className="panel-header">
        <BackLink />
        <h2 ref={heading} tabIndex={-1}>
          {SUPPORT_PAGE_TITLE}
        </h2>
      </header>

      <div className="messages memories groups">
        <p className="page-intro">
          Help from people and organizations outside this app. They are run by others, and we don&apos;t tell them
          anything about you.
        </p>

        {/* Before everything else, and shown even if the rest fails to load. Waits
            for the profile so U.S. users never see the generic version flash first. */}
        {!profile.isPending && <UrgentHelp country={profile.data?.values?.country} />}

        {groups.isPending && <LoadingLine className="empty">Loading…</LoadingLine>}
        {groups.isError && (
          <div className="empty" role="alert">
            <p>We could not load the groups. <ReportProblem area="groups" /></p>
            <button className="btn btn-primary" onClick={() => groups.refetch()}>
              Try again
            </button>
          </div>
        )}
        {/* Local help first and open: closed in a section further down, nobody noticed it. */}
        {groups.data && profile.isSuccess && (
          <NearYou groups={sections.nearby} city={profileCity(profile.data?.values)} />
        )}
        {groups.data && groups.data.groups.length === 0 && (
          <p>
            No groups have been checked for your country yet. If you haven&apos;t chosen your country, you can add it
            on <Link href="/chat/profile">About you</Link>.
          </p>
        )}
        {sections.talk.length > 0 && (
          <SupportSection
            id="talk"
            title="People to talk with"
            summary="Groups and phone lines led by an organization."
            count={countOf(sections.talk.length, "group", "groups")}
          >
            <ShortList items={sections.talk} noun="groups" render={(g) => <GroupCard key={g.id} group={g} />} />
          </SupportSection>
        )}

        {sections.learn.length > 0 && (
          <SupportSection
            id="learn"
            title="Learn about caregiving"
            summary={
              "Short guides from public health agencies, checked against their source" +
              (learnChecked ? " in " + learnChecked : "") +
              "."
            }
            count={countOf(sections.learn.length, "guide", "guides")}
          >
            <ShortList
              items={sections.learn}
              noun="guides"
              render={(a) => <ArticleCard key={a.id} article={a} showChecked={!learnChecked} />}
            />
          </SupportSection>
        )}
        {articles.isError && caregiver && (
          <p role="alert">
            We could not load the guides to read. <ReportProblem area="groups" />
          </p>
        )}

        {breakCount > 0 && (
          <SupportSection
            id="break"
            title={caregiver ? "A break and practical help" : "Practical help"}
            summary={
              caregiver
                ? "Time off from caring, and services that help with everyday needs."
                : "Services that help with everyday needs."
            }
            count={countOf(breakCount, "service", "services")}
          >
            <ul className="memory-list group-list">
              {sections.breakArticles.map((a) => (
                <ArticleCard key={a.id} article={a} />
              ))}
              {sections.breakGroups.map((g) => (
                <GroupCard key={g.id} group={g} />
              ))}
            </ul>
          </SupportSection>
        )}

        {sections.communities.length > 0 && (
          <SupportSection
            id="communities"
            title="Online communities"
            summary="Places to post and read messages from other people, at any time."
            count={countOf(sections.communities.length, "community", "communities")}
          >
            {/* First thing inside, next to the message boards, where strangers can message the user. */}
            <StayingSafe headingLevel={4} />
            {boards.length > 0 && (
              <ShortList items={boards} noun="message boards" render={(g) => <GroupCard key={g.id} group={g} />} />
            )}
            {reddit.length > 0 && (
              // Laid out like a card: a title, the note on how Reddit works (always
              // shown), then the same show/hide pill as "More details" for the list.
              <div className="group-subsection">
                <p className="group-reddit-title">Message boards on Reddit</p>
                <p>{REDDIT_NOTE}</p>
                <details className="group-reddit">
                  <summary className="toggle-pill">
                    <span className="when-closed">Show {reddit.length} communities</span>
                    <span className="when-open">Hide them</span>
                    {/* Visible cue only; screen readers already announce expanded/collapsed. */}
                    <MenuIcon name="chevron" className="toggle-chevron" />
                  </summary>
                  <ul className="memory-list group-list">
                    {reddit.map((group) => (
                      <GroupCard key={group.id} group={group} />
                    ))}
                  </ul>
                </details>
              </div>
            )}
          </SupportSection>
        )}
        {/* With no message boards shown, the advice still applies to every group. */}
        {sections.communities.length === 0 && sections.talk.length > 0 && <StayingSafe headingLevel={3} />}
      </div>
    </>
  );
}

/**
 * Groups for the user's own area, open at the top of the page. Without a city
 * on About you it asks for one instead: people did not know local groups
 * depend on it. With a city but nothing checked there yet, it says so, so the
 * national services below do not look like the only answer by mistake.
 */
function NearYou({ groups, city }: { groups: CommunityGroup[]; city: string }) {
  const changeCity = (
    <Link href={`/chat/profile${LOCATION_SETTING_HASH}`}>{city ? "Change your city" : "Add your city"}</Link>
  );
  if (groups.length > 0) {
    return (
      <section className="support-nearby" aria-labelledby="nearby-title">
        <div className="nearby-head">
          <PinIcon />
          <h3 id="nearby-title">Near you</h3>
        </div>
        <p>
          Groups and programs checked for <b>{city}</b>. {changeCity}
        </p>
        {/* Open, but three at first like the sections below, so it does not push them off screen. */}
        <ShortList items={groups} noun="services" render={(g) => <GroupCard key={g.id} group={g} />} />
      </section>
    );
  }
  if (!city) {
    return (
      <section className="support-nearby" aria-labelledby="nearby-title">
        <div className="nearby-head">
          <PinIcon />
          <h3 id="nearby-title">See help near you</h3>
        </div>
        <p>
          Tell us your city or region and we&apos;ll show local groups and programs where we have checked them. We
          only use it to find help near you, and we don&apos;t share it.
        </p>
        <Link className="btn btn-primary" href={`/chat/profile${LOCATION_SETTING_HASH}`}>
          Add your city
        </Link>
      </section>
    );
  }
  return (
    <p className="nearby-none">
      We haven&apos;t checked any local groups for <b>{city}</b> yet. The services below can help you find one
      nearby. {changeCity}
    </p>
  );
}

/** A map pin, for "Near you". Decorative: the heading says it. */
function PinIcon() {
  return (
    <span className="nearby-icon" aria-hidden="true">
      <svg viewBox="0 0 24 24" focusable="false">
        <path d="M12 21s-6.5-6.2-6.5-11.2a6.5 6.5 0 0 1 13 0C18.5 14.8 12 21 12 21Z" {...ICON_STROKE} />
        <circle cx="12" cy="9.8" r="2.4" {...ICON_STROKE} />
      </svg>
    </span>
  );
}

/** "3 groups", "1 guide". */
function countOf(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/**
 * One kind of help, closed at first: a row to tap with its icon, title, a
 * one-line description and how many there are, so the page opens on four
 * clear choices instead of a long list (the chips that jumped to each
 * section did not look tappable). Several can be open at once. The heading
 * is the button, so screen readers still find it by heading and hear
 * "expanded" or "collapsed". "If you need help now" stays above, always open.
 */
function SupportSection({
  id,
  title,
  summary,
  count,
  children,
}: {
  id: SupportSectionId;
  title: string;
  summary: string;
  count: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const bodyId = `${id}-body`;
  return (
    <section aria-labelledby={id} className={`support-section support-${id}`}>
      <h3 className="support-section-heading">
        <button
          id={id}
          type="button"
          className="support-toggle"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => setOpen((o) => !o)}
        >
          <SupportIcon name={id} />
          <span className="support-toggle-text">
            <span className="support-toggle-title">{title}</span>
            <span className="support-toggle-summary">{summary}</span>
            <span className="support-toggle-count">{count}</span>
          </span>
          <svg className="support-chevron" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
            <path d="M6 9l6 6 6-6" {...ICON_STROKE} strokeWidth={2.5} />
          </svg>
        </button>
      </h3>
      <div id={bodyId} className="support-section-body" hidden={!open}>
        {children}
      </div>
    </section>
  );
}

const ICON_STROKE = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

/** Decorative line drawings, one per section; the heading or link text names it. */
function SupportIcon({ name }: { name: SupportSectionId }) {
  return (
    <span className="support-icon" aria-hidden="true">
      <svg viewBox="0 0 24 24" focusable="false">
        {name === "talk" && (
          // A telephone handset.
          <path
            d="M5 4h3l1.5 4-2 1.2a11 11 0 0 0 5.3 5.3l1.2-2 4 1.5v3a2 2 0 0 1-2 2A15 15 0 0 1 3 6a2 2 0 0 1 2-2Z"
            {...ICON_STROKE}
          />
        )}
        {name === "learn" && (
          // An open book.
          <>
            <path d="M3 5.5c3-1.3 6-1.3 9 .5v14c-3-1.8-6-1.8-9-.5Z" {...ICON_STROKE} />
            <path d="M21 5.5c-3-1.3-6-1.3-9 .5v14c3-1.8 6-1.8 9-.5Z" {...ICON_STROKE} />
          </>
        )}
        {name === "break" && (
          // A cup of tea.
          <>
            <path d="M4 9h12v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5Z" {...ICON_STROKE} />
            <path d="M16 10.5h1.5a2.5 2.5 0 0 1 0 5H16" {...ICON_STROKE} />
            <path d="M8 3.5c-.8 1 .8 2 0 3M12 3.5c-.8 1 .8 2 0 3" {...ICON_STROKE} />
          </>
        )}
        {name === "communities" && (
          // Two speech bubbles.
          <>
            <path d="M3 5h11v7H8l-3 3v-3H3Z" {...ICON_STROKE} />
            <path d="M17 9h4v7h-2v3l-3-3h-5v-2" {...ICON_STROKE} />
          </>
        )}
      </svg>
    </span>
  );
}

/** Before "Call …": this button dials. Decorative, the words say it. */
function PhoneIcon() {
  return (
    <svg className="btn-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path
        d="M5 4h3l1.5 4-2 1.2a11 11 0 0 0 5.3 5.3l1.2-2 4 1.5v3a2 2 0 0 1-2 2A15 15 0 0 1 3 6a2 2 0 0 1 2-2Z"
        {...ICON_STROKE}
      />
    </svg>
  );
}

/** Before a website button: it opens a new tab, outside the app (screen readers hear "opens in a new tab"). */
function NewWindowIcon() {
  return (
    <svg className="btn-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" {...ICON_STROKE} />
      <path d="M14 4h6v6M20 4l-9 9" {...ICON_STROKE} />
    </svg>
  );
}

/** The first few items, then the rest behind "Show N more", to keep a long page short. */
function ShortList<T>({ items, noun, render }: { items: T[]; noun: string; render: (item: T) => ReactNode }) {
  const first = items.slice(0, SHORT_LIST);
  const rest = items.slice(SHORT_LIST);
  return (
    <>
      <ul className="memory-list group-list">{first.map(render)}</ul>
      {rest.length > 0 && (
        <details className="group-reddit short-list-more">
          <summary className="toggle-pill">
            <span className="when-closed">
              Show {rest.length} more {noun}
            </span>
            <span className="when-open">Show fewer</span>
            {/* Visible cue only; screen readers already announce expanded/collapsed. */}
            <MenuIcon name="chevron" className="toggle-chevron" />
          </summary>
          <ul className="memory-list group-list">{rest.map(render)}</ul>
        </details>
      )}
    </>
  );
}

/** An approved article: what it is, who published it, and a link to read it there. */
function ArticleCard({ article, showChecked = true }: { article: BrowseArticle; showChecked?: boolean }) {
  const url = safeWebsite(article.source_url);
  const site = url ? siteName(url) : null;
  const checked = formatReviewed(article.reviewed_at);
  return (
    <li className="memory-row group-card">
      <p className="card-kind">Guide</p>
      <h4>{article.title}</h4>
      <p>{article.summary}</p>
      <p className="group-facts-line">
        {article.publisher}
        {showChecked && checked ? " · Checked " + checked : ""}
      </p>
      {url && (
        <div className="group-actions">
          {/* Outlined, not filled: reading a page, unlike calling a group. */}
          <a className="btn btn-with-icon" href={url} target="_blank" rel="noopener noreferrer">
            <NewWindowIcon />
            {site ? "Read on " + site : "Read it"}
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        </div>
      )}
    </li>
  );
}

function UrgentHelp({ country }: { country: unknown }) {
  const lines = urgentHelp(country);
  return (
    <section className="memory-setting urgent-help" aria-labelledby="urgent-help-title">
      <div className="urgent-head">
        {/* An alert sign: decorative, the heading says what this is. */}
        <span className="urgent-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" focusable="false">
            <path d="M12 3.5 2.5 20h19Z" {...ICON_STROKE} />
            <path d="M12 10v4.5M12 17.2v.3" {...ICON_STROKE} />
          </svg>
        </span>
        <h3 id="urgent-help-title">If you need help now</h3>
      </div>
      {lines.length === 0 ? (
        <p>If someone is in danger or needs emergency medical help, call your local emergency services.</p>
      ) : (
        <ul className="urgent-list">
          {lines.map((line) => (
            <li key={line.tel}>
              <div>
                <p className="urgent-situation">{line.situation}</p>
                {line.detail && <p className="urgent-detail">{line.detail}</p>}
              </div>
              <a className={line.emergency ? "btn btn-danger urgent-call" : "btn btn-primary urgent-call"} href={line.tel}>
                <PhoneIcon />
                {line.action}
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function StayingSafe({ headingLevel }: { headingLevel: 3 | 4 }) {
  const Heading = headingLevel === 4 ? "h4" : "h3";
  return (
    <section className="memory-setting group-safety">
      {/* A shield with a tick: decorative, the heading says what this is. */}
      <svg className="safety-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <path d="M12 3 5 6v5.5c0 4.3 3 8 7 9.5 4-1.5 7-5.2 7-9.5V6Z" {...ICON_STROKE} />
        <path d="m9 12 2.2 2.2L15.5 10" {...ICON_STROKE} />
      </svg>
      <div>
        <Heading>Staying safe</Heading>
        {/* One note instead of two: who writes the posts, then the warning that matters. */}
        <p>
          Other members, not staff, write the posts and may message you. A real group never asks for money, gift cards
          or bank details. If anyone does, or wants to move the chat to another app, stop and talk to someone you trust.
        </p>
      </div>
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
  // One sentence on the card; the rest of the reviewed description under "More details".
  const { lead, rest } = splitDescription(group.description);
  const websiteLink = (className: string) =>
    website && (
      <a className={className + " btn-with-icon"} href={website} target="_blank" rel="noopener noreferrer">
        <NewWindowIcon />
        {reddit ? "Open on Reddit" : "Visit their website"}
        <span className="sr-only"> (opens in a new tab)</span>
      </a>
    );
  return (
    <li className="memory-row group-card">
      <h4>{group.name}</h4>
      <p>{lead}</p>
      {!reddit && <p className="group-facts-line">{cardFacts(group).join(" · ")}</p>}
      {/* One main action: call when there is a number, otherwise the website. */}
      <div className="group-actions">
        {tel ? (
          <a className="btn btn-primary btn-with-icon" href={tel}>
            <PhoneIcon />
            Call {group.phone}
          </a>
        ) : (
          websiteLink("btn btn-primary")
        )}
      </div>
      <details className="group-more">
        <summary className="toggle-pill">
          More details
          {/* Visible cue only; screen readers already announce expanded/collapsed. */}
          <MenuIcon name="chevron" className="toggle-chevron" />
        </summary>
        {rest && <p>{rest}</p>}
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
