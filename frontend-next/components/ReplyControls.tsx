"use client";

import { CHECK_IN_MOOD_OPTIONS } from "@/lib/caregiving";
import type { ChatInteraction, CheckInMood, SessionType } from "@/lib/types";
import { GameControllerIcon } from "./GameControllerIcon";

/**
 * One-tap mood answers (🙂 Doing okay · 😴 Tired · 😞 Struggling), under a
 * caregiver check-in question or the "How are you doing today?" greeting.
 * Typing an answer still works as usual.
 *
 * `onSkip` (the daily mood question): a quiet "Skip today" pill at the end of
 * the row, shaped like the moods but grey, with no emoji or colour. It was a
 * full-width "Skip for today" button under the chips, which looked like the
 * main choice, and then an underlined link, which in this app means "go to
 * another page".
 */
export function MoodChips({
  disabled,
  onChoose,
  onSkip,
}: {
  disabled: boolean;
  onChoose: (mood: CheckInMood, text: string) => void;
  onSkip?: () => void;
}) {
  return (
    <div className="check-in-moods" role="group" aria-labelledby="check-in-moods-label">
      <p id="check-in-moods-label" className="check-in-moods-label">
        Tap to answer, or type your own:
      </p>
      {CHECK_IN_MOOD_OPTIONS.map((o) => (
        <button
          key={o.mood}
          type="button"
          className={`mood-chip mood-chip-${o.mood}`}
          disabled={disabled}
          onClick={() => onChoose(o.mood, o.text)}
        >
          {/* The word carries the meaning; the emoji and colour only help it stand out. */}
          <span className="mood-emoji" aria-hidden="true">
            {o.emoji}
          </span>
          {o.label}
        </button>
      ))}
      {onSkip && (
        <button type="button" className="mood-chip mood-skip" disabled={disabled} onClick={onSkip}>
          Skip today
        </button>
      )}
    </div>
  );
}

type Control = { interaction: ChatInteraction; label: string };

const PAUSE: Control = { interaction: "pause", label: "Pause here" };

/**
 * Each kind of conversation in its own words; the same three requests
 * underneath (the backend knows every label: REPLY_BUTTON_TEXT in
 * backend/gmmar/initiative.py).
 * - Journaling listens and reflects; advice only when asked, so no
 *   suggestions button (typing "any suggestions?" still works).
 * - Information answers directly and adds no unrequested advice, so no
 *   "Give advice"; "Tell me more" asks for more on the same question.
 * - Planning works towards one small step, so it asks for a step.
 */
const CONTROLS: Record<SessionType, Control[]> = {
  talk: [
    { interaction: "keep_talking", label: "Keep talking" },
    { interaction: "suggestions", label: "Give advice" },
    PAUSE,
  ],
  journal: [{ interaction: "keep_talking", label: "Keep reflecting" }, PAUSE],
  information: [{ interaction: "keep_talking", label: "Tell me more" }, PAUSE],
  plan: [
    { interaction: "keep_talking", label: "Keep planning" },
    { interaction: "suggestions", label: "Suggest a step" },
    PAUSE,
  ],
};

/**
 * The controls offered in a conversation of this type. `adviceGiven`: the
 * reply already was advice, so asking for it again is not offered.
 */
export function replyControlsFor(
  sessionType: SessionType,
  {
    pausedOnly,
    adviceGiven = false,
    answeringCheckIn = false,
  }: { pausedOnly: boolean; adviceGiven?: boolean; answeringCheckIn?: boolean },
): Control[] {
  const controls = CONTROLS[sessionType];
  // After a pause, only offer to carry on.
  if (pausedOnly) return controls.filter((c) => c.interaction === "keep_talking");
  // A caregiver check-in question has its own mood chips; keep only the way out.
  if (answeringCheckIn) return controls.filter((c) => c.interaction === "pause");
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
  /** The reply asked a caregiver how they are, and mood chips are shown above. */
  answeringCheckIn?: boolean;
  disabled: boolean;
  onChoose: (interaction: ChatInteraction, label: string) => void;
  /** Placed after the reply buttons (the "More" toggle). */
  children?: React.ReactNode;
};

/**
 * Optional ways to answer without typing. They let the user carry on, ask
 * for ideas, or stop, so no reply ever has to demand a response.
 */
export function ReplyControls({
  sessionType,
  pausedOnly,
  adviceGiven = false,
  answeringCheckIn = false,
  disabled,
  onChoose,
  children,
}: Props) {
  return (
    <div className="reply-controls" role="group" aria-label="Ways to reply">
      {replyControlsFor(sessionType, { pausedOnly, adviceGiven, answeringCheckIn }).map((c) => (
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
