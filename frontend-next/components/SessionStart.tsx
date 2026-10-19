"use client";

import type { SessionType } from "@/lib/types";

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

/** First question of a new conversation: what would you like to do? */
export function PurposeChoice({ onChoose }: { onChoose: (type: SessionType) => void }) {
  return (
    <section className="privacy-choice" aria-labelledby="purpose-choice-title">
      <h3 id="purpose-choice-title">What would you like to do?</h3>
      <div className="privacy-options">
        {ORDER.map((type) => (
          <button key={type} className="btn privacy-option" onClick={() => onChoose(type)}>
            <span className="choice-label">{SESSION_LABELS[type]}</span>
            <span className="choice-description">{DESCRIPTIONS[type]}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
