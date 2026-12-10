"use client";

import Link from "next/link";
import { mediaUrl } from "@/lib/media";
import { TOPICS, type TopicKey } from "@/lib/topics";
import type { ConversationFocus, SessionType } from "@/lib/types";
import { LinkPending } from "./LinkPending";
import { MenuIcon, type MenuIconName } from "./MenuIcons";

/**
 * About you, opened at "Who are you looking for support for?" (marked and
 * focused there, app/chat/profile/page.tsx). Caregiver support is that one
 * answer, fifth on a page whose name does not mention caring.
 */
export const CAREGIVER_SETTING_HASH = "#caregiver-role";
export const CAREGIVER_SETTING_HREF = `/chat/profile${CAREGIVER_SETTING_HASH}`;

export const SESSION_LABELS: Record<SessionType, string> = {
  talk: "Talk freely",
  journal: "Reflect on my day",
  information: "Ask for information",
  plan: "Plan a small next step",
};

const DESCRIPTIONS: Record<SessionType, string> = {
  // Says that questions go here too, now that "Ask for information" is not
  // offered: it answered the same way (direct questions get direct answers).
  talk: "Chat about anything, or ask me a question.",
  journal: "I listen and reflect back what you share.",
  information: "Get a clear, direct answer to a question.",
  plan: "Choose one small, manageable step together.",
};

// "Ask for information" and "Plan a small next step" are no longer offered:
// Talk freely already answers questions directly and helps plan when asked,
// and two more cards beside the topics were too many choices. Conversations
// of those kinds still open and work.
const ORDER: SessionType[] = ["talk", "journal"];

/** One picture per kind of conversation, as on the app's other choice cards. */
const ICONS: Record<SessionType, MenuIconName> = {
  talk: "feedback", // a speech bubble
  journal: "summaries", // a journal page
  information: "help", // a question mark
  plan: "flag", // a step to aim for
};

/**
 * A card laid out like the rows on Settings and Games: the icon in its own
 * column, the title with its description beside it, the arrow at the far end.
 * Without an icon (a game's levels) the text starts at the edge.
 */
export function OptionBody({
  icon,
  title,
  description,
}: {
  icon?: MenuIconName;
  title: React.ReactNode;
  description: string;
}) {
  return (
    <>
      {icon && <MenuIcon name={icon} />}
      <span className="privacy-option-text">
        <span className="choice-label">{title}</span>
        <span className="choice-description">{description}</span>
      </span>
      <span aria-hidden="true" className="other-activity-arrow">
        <MenuIcon name="forward" />
      </span>
    </>
  );
}

export const CARE_LABEL = "Help caring for someone";

/** "What would you like to do, Jiyuan?", or without the name when there is none. */
export function startQuestion(preferredName?: string | null): string {
  const name = preferredName?.trim();
  return name ? `What would you like to do, ${name}?` : "What would you like to do?";
}

/**
 * First question of a new conversation: what would you like to do? Talk
 * freely or Reflect on my day, or talk freely about a topic. Caregivers see
 * their own topic first ("Caring for my parent": the conversation about the
 * person they care for, focus "care"; it was a wide card of its own, but it
 * only differs from Talk freely in its first question).
 */
export function PurposeChoice({
  onChoose,
  showCare = false,
  careLabel = "Caring for someone",
  offerCare = false,
  resume,
  assistantName,
  avatarUrl,
  preferredName,
}: {
  onChoose: (type: SessionType, focus: ConversationFocus, topic?: TopicKey | null) => void;
  showCare?: boolean;
  /** The caregiver's topic, named from their profile (lib/topics.ts careTopicLabel). */
  careLabel?: string;
  /** Not set up as a caregiver: say where caregiver support is turned on. */
  offerCare?: boolean;
  /** Coming back: the recent conversation to pick up (lib/continueConversation.ts). */
  resume?: { href: string; title: string; when: string };
  /** Who asks the question: the assistant's name and picture, as on its replies. */
  assistantName?: string;
  avatarUrl?: string | null;
  /** About you: what the person likes to be called. */
  preferredName?: string | null;
}) {
  const avatar = mediaUrl(avatarUrl);
  return (
    <section
      className="privacy-choice"
      aria-labelledby={resume ? "resume-choice-title purpose-choice-title" : "purpose-choice-title"}
    >
      {/* Keep going, or start something new: picking up yesterday's
          conversation was the step people could not find (it was only in the
          sidebar). Under a heading of its own, so it does not read as one more
          kind of new conversation (caregivers' "Help caring for someone" is a
          wide card at the top too). */}
      {resume && (
        <>
          <h3 id="resume-choice-title">Pick up where you left off</h3>
          <div className="privacy-options">
            <Link className="btn privacy-option privacy-option-featured continue-option" href={resume.href}>
              {/* A page change, not a step here: say it is opening until it appears. */}
              <LinkPending
                whilePending={<OptionBody icon="history" title={`Continue “${resume.title}”`} description="Opening…" />}
              >
                <OptionBody icon="history" title={`Continue “${resume.title}”`} description={resume.when} />
              </LinkPending>
            </Link>
          </div>
        </>
      )}
      {resume ? (
        <h3 id="purpose-choice-title">Or start something new</h3>
      ) : (
        // The assistant asks, with its picture and name as on its replies:
        // the screen read like a form with two plain headings. No "Good
        // afternoon": its first message says that.
        <div className="start-welcome">
          {avatar && (
            // eslint-disable-next-line @next/next/no-img-element
            <img className="start-welcome-avatar" src={avatar} alt="" width={56} height={56} />
          )}
          <div>
            {assistantName && <p className="start-welcome-who">{assistantName}</p>}
            <h3 id="purpose-choice-title" className="start-welcome-question">
              {startQuestion(preferredName)}
            </h3>
          </div>
        </div>
      )}
      <div className="privacy-options">
        {ORDER.map((type) => (
          <button key={type} className="btn privacy-option" onClick={() => onChoose(type, "self")}>
            <OptionBody icon={ICONS[type]} title={SESSION_LABELS[type]} description={DESCRIPTIONS[type]} />
          </button>
        ))}
      </div>
      {/* Topics: a way into Talk freely, so under it and in its words. One
          tap starts the conversation; the assistant asks about the topic, so
          no hint says so (the screen was crowded with it). */}
      <div className="topic-choice" role="group" aria-labelledby="topic-choice-title">
        <p id="topic-choice-title" className="topic-choice-title">
          Or talk freely about…
        </p>
        <div className="topic-list">
          {/* Only caregivers, and likely why they came: first, a little stronger. */}
          {showCare && (
            <button
              type="button"
              className="btn btn-with-icon topic-option topic-option-care"
              onClick={() => onChoose("talk", "care")}
            >
              <MenuIcon name="care" />
              {careLabel}
            </button>
          )}
          {TOPICS.map((topic) => (
            <button
              key={topic.key}
              type="button"
              className="btn topic-option"
              onClick={() => onChoose("talk", "self", topic.key)}
            >
              {topic.label}
            </button>
          ))}
        </div>
      </div>
      {/* Someone who answered "Just me" at setup and later starts caring for
          someone had no sign that "Help caring for someone" exists. */}
      {offerCare && (
        // A line of text rather than an outlined pill, which looked like one
        // more topic. Still a 44px target in body-size text, not fine print.
        <p className="care-offer">
          <Link className="care-offer-link" href={CAREGIVER_SETTING_HREF}>
            Caring for someone? <span className="care-offer-action">Turn on caregiver support</span>
          </Link>
        </p>
      )}
    </section>
  );
}
