import { useEffect, useRef } from "react";
import { mediaUrl } from "@/lib/media";
import type { GameAction, GameOption, GameView } from "@/lib/types";
import { Board, boardColumns, CardGrid, MIN_CARD, MIN_LETTER, MIN_SQUARE, useBoardFit } from "./Board";
import { SeedBox } from "./Garden";
import { TextAnswer } from "./TextAnswer";

/** The longest answer still set side by side with the others. */
const SHORT_ANSWER = 14;

/**
 * Whether a question's answers go side by side on a wide screen ("$6", "$5",
 * "$7"): two to four short answers in words alone. Full-width bars for a
 * few characters each sent the eye across the whole screen and pushed the
 * game's buttons down; longer answers (a quiz's phrases) stay one a line.
 * On a narrow screen they stay one a line too (layout.css).
 */
export function answersInRow(options: GameOption[]): boolean {
  return (
    options.length >= 2 &&
    options.length <= 4 &&
    options.every((o) => !o.image_url && !o.description && o.label.length <= SHORT_ANSWER)
  );
}

/**
 * What a game screen asks the player for: a board's squares, picture cards,
 * a typed answer, seed packets, or answers to choose from.
 */
export function GameInput({
  view,
  busy,
  onAction,
  onBoardFit,
}: {
  view: GameView;
  busy: boolean;
  onAction: (a: GameAction) => void;
  /** The board's fitted width, kept for the end screen. */
  onBoardFit?: (fit: number | null) => void;
}) {
  const boardRef = useRef<HTMLUListElement>(null);
  const isBoard = view.type === "board";
  const cols = isBoard ? view.board_columns ?? 3 : boardColumns(view.options.length);
  const fit = useBoardFit(
    boardRef,
    view.type === "card_grid" || isBoard ? cols : 0,
    Math.ceil(view.options.length / cols),
    // A letter square can be smaller than a picture card and still be easy to tap.
    isBoard ? (cols > 4 ? MIN_LETTER : MIN_SQUARE) : MIN_CARD,
  );
  useEffect(() => {
    if (isBoard) onBoardFit?.(fit);
  }, [isBoard, fit, onBoardFit]);
  const choose = (o: GameOption) => onAction({ type: "choose", option_id: o.id });

  if (isBoard) {
    return <Board view={view} busy={busy} onChoose={choose} boardRef={boardRef} fit={fit} />;
  }

  if (view.type === "card_grid") {
    return <CardGrid view={view} busy={busy} onChoose={choose} boardRef={boardRef} cols={cols} fit={fit} />;
  }

  if (view.type === "text_input") {
    return <TextAnswer view={view} busy={busy} onAction={onAction} />;
  }

  // A lone choice is not an answer to pick but the way on ("Next picture"):
  // the main button, not one more answer card.
  if (view.type === "choice" && view.options.length === 1) {
    const only = view.options[0];
    return (
      <div className="game-controls">
        <button className="btn btn-primary" disabled={busy} onClick={() => choose(only)}>
          {only.label}
        </button>
      </div>
    );
  }

  // My Garden's seed screen: paper seed packets standing in a wooden seed box.
  if (view.type === "image_choice" && view.ongoing) {
    return <SeedBox view={view} busy={busy} onChoose={choose} />;
  }

  // choice and image_choice
  return (
    <div
      className={
        view.type === "image_choice"
          ? "game-options image-options"
          : // Things to do for an ongoing game's plant, not answers: side by side.
            view.ongoing
            ? "game-options care-actions"
            : // A picture to put in one of two groups, or three (Sort It Out).
            view.image_url && view.options.length === 2
            ? "game-options two-groups"
            : view.image_url && view.options.length === 3
              ? "game-options three-groups"
              : answersInRow(view.options)
                ? "game-options answers-row"
                : "game-options"
      }
      style={{ "--answers": view.options.length } as React.CSSProperties}
    >
      {view.options.map((o) => {
        const src = mediaUrl(o.image_url);
        return (
          <button
            key={o.id}
            // An answer already tried (Everyday Maths, working it out together):
            // set aside in its place, so the others do not move.
            className={
              o.disabled
                ? "btn game-option is-ruled-out"
                : // Care already given (My Garden): quieter, with a tick.
                  o.state === "done"
                  ? "btn game-option is-done"
                  : "btn game-option"
            }
            disabled={busy || o.disabled}
            onClick={() => choose(o)}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            {src && <img src={src} alt="" />}
            <span>{o.label}</span>
            {o.description && <span className="choice-description">{o.description}</span>}
          </button>
        );
      })}
    </div>
  );
}
