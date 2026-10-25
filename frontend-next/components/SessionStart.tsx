"use client";

import type { ConversationFocus, SessionType } from "@/lib/types";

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
  showCare = false,
}: {
  onChoose: (type: SessionType, focus: ConversationFocus) => void;
  showCare?: boolean;
}) {
  return (
    <section className="privacy-choice" aria-labelledby="purpose-choice-title">
      <h3 id="purpose-choice-title">What would you like to do?</h3>
      <div className="privacy-options">
        {ORDER.map((type) => (
          <button key={type} className="btn privacy-option" onClick={() => onChoose(type, "self")}>
            <span className="choice-label">{SESSION_LABELS[type]}</span>
            <span className="choice-description">{DESCRIPTIONS[type]}</span>
          </button>
        ))}
        {showCare && (
          <button className="btn privacy-option" onClick={() => onChoose("talk", "care")}>
            <span className="choice-label">{CARE_LABEL}</span>
            <span className="choice-description">{CARE_DESCRIPTION}</span>
          </button>
        )}
      </div>
    </section>
  );
}
