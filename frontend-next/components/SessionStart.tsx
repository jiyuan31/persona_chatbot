"use client";

import Link from "next/link";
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
  talk: "Chat about anything on your mind.",
  journal: "I listen and reflect back what you share. Advice only if you ask for it.",
  information: "Get a clear, direct answer to a question.",
  plan: "Choose one small, manageable step together.",
};

const ORDER: SessionType[] = ["talk", "journal", "information", "plan"];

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
const CARE_DESCRIPTION = "Practical help and support with caring for a family member or friend.";

/**
 * First question of a new conversation: what would you like to do?
 * Caregivers also see "Help caring for someone": a free conversation
 * (session type "talk") about the person they care for (focus "care").
 */
export function PurposeChoice({
  onChoose,
  onPlayGame,
  showCare = false,
  offerCare = false,
  resume,
}: {
  onChoose: (type: SessionType, focus: ConversationFocus) => void;
  /** Offer "Play a game" for people who came for a game, not a chat. */
  onPlayGame?: () => void;
  showCare?: boolean;
  /** Not set up as a caregiver: say where caregiver support is turned on. */
  offerCare?: boolean;
  /** Coming back: the recent conversation to pick up (lib/continueConversation.ts). */
  resume?: { href: string; title: string; when: string };
}) {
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
      <h3 id="purpose-choice-title">{resume ? "Or start something new" : "What would you like to do?"}</h3>
      <div className="privacy-options">
        {/* Only caregivers see this, and it is likely why they came: first, full width. */}
        {showCare && (
          <button className="btn privacy-option privacy-option-featured" onClick={() => onChoose("talk", "care")}>
            <OptionBody icon="care" title={CARE_LABEL} description={CARE_DESCRIPTION} />
          </button>
        )}
        {ORDER.map((type) => (
          <button key={type} className="btn privacy-option" onClick={() => onChoose(type, "self")}>
            <OptionBody icon={ICONS[type]} title={SESSION_LABELS[type]} description={DESCRIPTIONS[type]} />
          </button>
        ))}
      </div>
      {/* Someone who answered "Just me" at setup and later starts caring for
          someone had no sign that "Help caring for someone" exists. */}
      {offerCare && (
        // A quiet pill rather than a text link: as grey text with an underline
        // it read like fine print and was a one-line target. The heart is the
        // icon of "Help caring for someone", which it turns on.
        <p className="care-offer">
          <Link className="btn btn-quiet btn-with-icon" href={CAREGIVER_SETTING_HREF}>
            <MenuIcon name="care" />
            <span>
              Caring for someone? <strong className="care-offer-action">Turn on caregiver support</strong>
            </span>
          </Link>
        </p>
      )}
      {onPlayGame && (
        // Set apart from the conversation types above: it opens the Games
        // page instead of starting a conversation.
        <div className="other-activity">
          <p className="other-activity-lead">Or, for a change of pace:</p>
          <button className="btn privacy-option other-activity-option" onClick={onPlayGame}>
            <OptionBody
              icon="games"
              title="Play a game"
              description="Quizzes, puzzles, word and memory games. No time limits."
            />
          </button>
        </div>
      )}
    </section>
  );
}
