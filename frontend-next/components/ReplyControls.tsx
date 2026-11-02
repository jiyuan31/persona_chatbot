"use client";

import type { ChatInteraction, SessionType } from "@/lib/types";
import { GameControllerIcon } from "./GameControllerIcon";

type Control = { interaction: ChatInteraction; label: string };

/**
 * The controls offered in a conversation of this type. `adviceGiven`: the
 * reply already was advice, so asking for it again is not offered.
 */
export function replyControlsFor(
  sessionType: SessionType,
  { pausedOnly, adviceGiven = false }: { pausedOnly: boolean; adviceGiven?: boolean },
): Control[] {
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
          { interaction: "suggestions", label: "Give advice" },
          { interaction: "pause", label: "Pause here" },
        ];
  // After a pause, only offer to carry on.
  if (pausedOnly) return controls.filter((c) => c.interaction === "keep_talking");
  return adviceGiven ? controls.filter((c) => c.interaction !== "suggestions") : controls;
}

/** Whether a reply was advice: the assistant recommended, or was asked to. */
export function isAdviceReply(metadata: { gmmar_stage?: string | null; interaction?: ChatInteraction } | undefined) {
  return metadata?.gmmar_stage === "recommend" || metadata?.interaction === "suggestions";
}

type Props = {
  sessionType: SessionType;
  pausedOnly: boolean;
  adviceGiven?: boolean;
  disabled: boolean;
  onChoose: (interaction: ChatInteraction, label: string) => void;
  /** Placed after the reply buttons (the "More" toggle). */
  children?: React.ReactNode;
};

/**
 * Optional ways to answer without typing. They let the user carry on, ask
 * for ideas, or stop, so no reply ever has to demand a response.
 */
export function ReplyControls({ sessionType, pausedOnly, adviceGiven = false, disabled, onChoose, children }: Props) {
  return (
    <div className="reply-controls" role="group" aria-label="Ways to reply">
      {replyControlsFor(sessionType, { pausedOnly, adviceGiven }).map((c) => (
        <button key={c.interaction} type="button" className="btn" disabled={disabled} onClick={() => onChoose(c.interaction, c.label)}>
          {c.label}
        </button>
      ))}
      {children}
    </div>
  );
}

/**
 * "Play a game", next to the summary button: something to do besides
 * answering. Offered after a pause too: a game is a natural break.
 */
export function PlayGameButton({ disabled, onClick }: { disabled: boolean; onClick: () => void }) {
  return (
    <button type="button" className="btn btn-with-icon extra-action" disabled={disabled} onClick={onClick}>
      <GameControllerIcon />
      Play a game
    </button>
  );
}
