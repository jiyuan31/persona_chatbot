"use client";

import type { ConversationFocus, SessionType } from "@/lib/types";
import { GameControllerIcon } from "./GameControllerIcon";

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
}: {
  onChoose: (type: SessionType, focus: ConversationFocus) => void;
  /** Offer "Play a game" for people who came for a game, not a chat. */
  onPlayGame?: () => void;
  showCare?: boolean;
}) {
  return (
    <section className="privacy-choice" aria-labelledby="purpose-choice-title">
      <h3 id="purpose-choice-title">What would you like to do?</h3>
      <div className="privacy-options">
        {/* Only caregivers see this, and it is likely why they came: first, full width. */}
        {showCare && (
          <button className="btn privacy-option privacy-option-featured" onClick={() => onChoose("talk", "care")}>
            <span className="choice-label">{CARE_LABEL}</span>
            <span className="choice-description">{CARE_DESCRIPTION}</span>
          </button>
        )}
        {ORDER.map((type) => (
          <button key={type} className="btn privacy-option" onClick={() => onChoose(type, "self")}>
            <span className="choice-label">{SESSION_LABELS[type]}</span>
            <span className="choice-description">{DESCRIPTIONS[type]}</span>
          </button>
        ))}
      </div>
      {onPlayGame && (
        // Set apart from the conversation types above: it opens the Games
        // page instead of starting a conversation.
        <div className="other-activity">
          <p className="other-activity-lead">Or, for a change of pace:</p>
          <button className="btn privacy-option other-activity-option" onClick={onPlayGame}>
            <span className="choice-label choice-label-with-icon">
              <GameControllerIcon />
              Play a game
              <span aria-hidden="true" className="other-activity-arrow">
                →
              </span>
            </span>
            <span className="choice-description">Quizzes, puzzles, word and memory games. No time limits.</span>
          </button>
        </div>
      )}
    </section>
  );
}
