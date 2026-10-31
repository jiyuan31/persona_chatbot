"use client";

import type { ChatInteraction, SessionType } from "@/lib/types";
import { GameControllerIcon } from "./GameControllerIcon";

type Control = { interaction: ChatInteraction; label: string };

/** The controls offered in a conversation of this type. */
export function replyControlsFor(sessionType: SessionType, { pausedOnly }: { pausedOnly: boolean }): Control[] {
  // Journaling listens and reflects; advice is given only when the user asks,
  // so it offers no suggestions button (typing "any suggestions?" still works).
  const controls: Control[] =
    sessionType === "journal"
      ? [
          { interaction: "keep_talking", label: "Keep reflecting" },
          { interaction: "pause", label: "Pause here" },
        ]
      : [
          { interaction: "keep_talking", label: "Keep talking" },
          { interaction: "suggestions", label: "Give me suggestions" },
          { interaction: "pause", label: "Pause here" },
        ];
  // After a pause, only offer to carry on.
  return pausedOnly ? controls.filter((c) => c.interaction === "keep_talking") : controls;
}

type Props = {
  sessionType: SessionType;
  pausedOnly: boolean;
  disabled: boolean;
  onChoose: (interaction: ChatInteraction, label: string) => void;
};

/**
 * Optional ways to answer without typing. They let the user carry on, ask
 * for ideas, or stop, so no reply ever has to demand a response.
 */
export function ReplyControls({ sessionType, pausedOnly, disabled, onChoose }: Props) {
  return (
    <div className="reply-controls" role="group" aria-label="Ways to reply">
      {replyControlsFor(sessionType, { pausedOnly }).map((c) => (
        <button key={c.interaction} type="button" className="btn" disabled={disabled} onClick={() => onChoose(c.interaction, c.label)}>
          {c.label}
        </button>
      ))}
    </div>
  );
}

/**
 * "Play a game", next to the summary button: something to do besides
 * answering. Offered after a pause too: a game is a natural break.
 */
export function PlayGameButton({ disabled, onClick }: { disabled: boolean; onClick: () => void }) {
  return (
    <button type="button" className="btn btn-with-icon" disabled={disabled} onClick={onClick}>
      <GameControllerIcon />
      Play a game
    </button>
  );
}
