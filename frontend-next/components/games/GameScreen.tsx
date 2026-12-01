import { useRef } from "react";
import { Celebration } from "../Celebration";
import { MenuIcon } from "../MenuIcons";
import { PlantPicture } from "../PlantPicture";
import { StickerNews } from "../StickerAlbums";
import { mediaUrl } from "@/lib/media";
import type { GameAction, GameOption, GameSession, GameView } from "@/lib/types";
import { Board } from "./Board";
import { GameInput } from "./GameInput";
import { ASKS, FINISHED } from "./gameShared";
import { GardenScene, Meters, Shelf } from "./Garden";

/**
 * A game being played, or its end screen: progress, the last move's result,
 * the question (with its picture), what to answer with, and the game's
 * buttons. The backend owns the rules; this only shows its view.
 */
export function GameScreen({
  session,
  note,
  busy,
  onAction,
  onPlayAgain,
  onClose,
  closeLabel,
}: {
  session: GameSession;
  /** A gentle safety note shown above the next question (CAUTION). */
  note: string | null;
  busy: boolean;
  onAction: (a: GameAction) => void;
  onPlayAgain: () => void;
  onClose?: () => void;
  closeLabel: string;
}) {
  const { view, status } = session;
  // The board's size while playing, kept for the end screen: drawn afresh
  // there, the grid jumped to another size when the game finished.
  const boardFit = useRef<number | null>(null);
  const finished = FINISHED.has(status) || view.type === "summary";
  const image = mediaUrl(view.image_url);
  // A picture to talk about together (Memory Lane's): no result to show.
  const talk = (view.talking_points?.length ?? 0) > 0;
  // A question with answers below it: the result and the question keep a
  // fixed height (and a picture, Sort It Out's, a fixed size), so the
  // answers stay put.
  const steady = (ASKS.has(view.type) || view.type === "card_grid" || view.type === "board") && !finished && !talk;
  const layers = (view.image_layers ?? []).map(mediaUrl).filter((src): src is string => !!src);
  // My Garden's plant screen: the plant standing on a wide windowsill, with
  // its name, how it is and its needs on a wooden plaque beside it.
  const scene = view.ongoing && !!view.image_backdrop;
  const picture =
    image &&
    (view.ongoing ? (
      // My Garden's plant: fades between stages and plays its effects.
      <PlantPicture
        src={image}
        backdrop={scene ? null : mediaUrl(view.image_backdrop)}
        className={scene ? "garden-plant game-image-stack" : undefined}
        layers={layers}
        alt={view.image_alt ?? ""}
        effects={view.effects ?? []}
        effectKey={view.effect_key}
        rememberAs={session.session_id}
      />
    ) : layers.length > 0 ? (
      // Visitors drawn over the picture (My Garden's greenfly, a ladybird); the
      // first picture's description covers them.
      <span className="game-image game-image-stack" role="img" aria-label={view.image_alt ?? ""}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={image} alt="" />
        {layers.map((src) => (
          // eslint-disable-next-line @next/next/no-img-element
          <img key={src} src={src} alt="" />
        ))}
      </span>
    ) : (
      // eslint-disable-next-line @next/next/no-img-element
      <img className="game-image" src={image} alt={view.image_alt ?? ""} />
    ));
  // A picture board's or a board game's results and instructions are one line each.
  const board = view.type === "card_grid" || view.type === "board";
  const feedback = view.feedback && (
    <p className={view.feedback_correct ? "game-feedback is-right" : "game-feedback"}>
      {view.feedback_correct && <MenuIcon name="check" />}
      <span>{view.feedback}</span>
    </p>
  );

  return (
    <section className="game-screen" aria-label={view.title ?? "Game"}>
      {finished && view.perfect_score && <Celebration />}
      {/* Beat an earlier best at this level: a small gold note (a perfect
          score already has its celebration, so it only shows otherwise). */}
      {finished && view.personal_best && !view.perfect_score && (
        <p className="game-new-best" role="status">
          <MenuIcon name="star" /> Your best yet!
        </p>
      )}
      {view.progress_text && (
        <div className="game-progress-row">
          <p className="game-progress">{view.progress_text}</p>
          <ProgressDots view={view} />
        </div>
      )}
      {note && (
        <p className="game-note" role="status">
          {note}
        </p>
      )}
      {/* The last move's result, then what comes next, read out together after
          each move. The result is its own card (a tick when right): run into
          the next question, a quick reader missed whether they were right. */}
      {/* A screen's own picture comes before its question: the picture is
          what the question is about. Memory Lane's leads the screen; a
          picture to sort (Sort It Out) comes after the last one's result,
          which is about the picture before. */}
      {!steady && picture}
      <div
        className={
          steady
            ? `game-turn is-steady${board ? " is-board" : ""}${view.type === "image_choice" ? " is-pictures" : ""}`
            : "game-turn"
        }
        aria-live="polite"
      >
        {/* On a question screen the result always has its room, empty on the
            first question and after a skip: as it came and went (one to three
            lines), the answers below moved, and a tap aimed where an answer
            had been could land on another. */}
        {steady ? (
          <div className="game-feedback-slot">{feedback}</div>
        ) : (
          feedback
        )}
        {!finished && view.sequence && view.sequence.length > 0 && <PatternRow steps={view.sequence} />}
        {scene && picture ? (
          <GardenScene view={view} plant={picture} />
        ) : steady && picture ? (
          // Sort It Out: the picture with its name and question beside it,
          // so the picture, the question and both answers fit a laptop screen.
          <div className="game-picture-row">
            {picture}
            <div className="game-picture-text">
              {view.ongoing && view.message.includes("\n") ? (
                // A plant's name as the title, how it is as a softer line beneath.
                <p className="game-message game-question game-title-status">
                  <span className="game-title">{view.message.split("\n")[0]}</span>
                  <span className="game-status">{view.message.split("\n").slice(1).join(" ")}</span>
                </p>
              ) : (
                <p className="game-message game-question">{view.message}</p>
              )}
              {view.meters && view.meters.length > 0 && <Meters meters={view.meters} />}
            </div>
          </div>
        ) : (
          <p className={ASKS.has(view.type) ? "game-message game-question" : "game-message"}>{view.message}</p>
        )}
        {!finished && view.talking_points && view.talking_points.length > 0 && (
          <div className="game-talking-points">
            <p>Things to ask:</p>
            <ul>
              {view.talking_points.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {/* How each answer went, at the end only (never while playing): a drawn
          tick for each right one, a plain circle for the rest, no red. The
          sentence above already says the score, so this is hidden from
          screen readers. */}
      {finished && view.result_marks && view.result_marks.length > 0 && (
        <ol className="game-results" aria-hidden="true">
          {view.result_marks.map((right, i) => (
            <li key={i} className={right ? "is-right" : undefined}>
              {right && <MenuIcon name="check" />}
            </li>
          ))}
        </ol>
      )}
      {/* A finished board stays in view (the winning line, every hidden word). */}
      {finished && view.board_columns && view.options.length > 0 && (
        <Board view={view} busy fit={boardFit.current} />
      )}
      {/* After the result: a sticker for the collection on the Games page. */}
      {finished && <StickerNews sticker={view.new_sticker} note={view.sticker_note} />}
      {finished || view.type === "message" ? (
        <div className="game-controls">
          {finished && (
            <button className="btn btn-primary" onClick={onPlayAgain}>
              Play another game
            </button>
          )}
          {onClose && (
            <button className="btn" onClick={onClose}>
              {closeLabel}
            </button>
          )}
        </div>
      ) : status === "paused" ? (
        <div className="game-controls">
          <p>The game is paused.</p>
          <button className="btn btn-primary" disabled={busy} onClick={() => onAction({ type: "resume" })}>
            Resume
          </button>
          <button className="btn btn-quiet btn-quiet-danger" disabled={busy} onClick={() => onAction({ type: "end" })}>
            End game
          </button>
        </div>
      ) : (
        <>
          <GameInput view={view} busy={busy} onAction={onAction} onBoardFit={(fit) => (boardFit.current = fit)} />
          {/* Below a line and quieter than the answers above, so none is
              taken for one more answer; End game in red. */}
          <div className="game-controls game-controls-play">
            {/* An ongoing game (My Garden) is never ended: leaving keeps it,
                caught up next time from the days away. */}
            {view.ongoing && (
              <button className="btn btn-quiet" disabled={busy} onClick={onPlayAgain}>
                Done for today
              </button>
            )}
            {view.can_hint && (
              <button className="btn btn-quiet" disabled={busy} onClick={() => onAction({ type: "hint" })}>
                Give me a hint
              </button>
            )}
            {view.can_skip && (
              <button className="btn btn-quiet" disabled={busy} onClick={() => onAction({ type: "skip" })}>
                Skip
              </button>
            )}
            {view.can_pause && (
              <button className="btn btn-quiet" disabled={busy} onClick={() => onAction({ type: "pause" })}>
                Pause
              </button>
            )}
            {view.can_end && (
              <button
                className="btn btn-quiet btn-quiet-danger"
                disabled={busy}
                onClick={() => onAction({ type: "end" })}
              >
                End game
              </button>
            )}
          </div>
          {/* Under the buttons, so a growing garden never pushes them down. */}
          {view.shelf_title ? (
            <Shelf view={view} />
          ) : (
            // Nothing kept yet (My Garden before its first flower): one quiet
            // line saying what is to come, not an empty scene.
            view.shelf_empty && <p className="game-shelf-teaser">{view.shelf_empty}</p>
          )}
        </>
      )}
    </section>
  );
}

/**
 * "Question 2 of 5" as a row of dots: filled for each one done, a ring on the
 * one being answered, hollow for the rest. Only a picture of the words beside
 * it, so hidden from screen readers. Left out for long games, where dots
 * would wrap.
 */
function ProgressDots({ view }: { view: GameView }) {
  const done = view.progress_done;
  const total = view.progress_total;
  if (done == null || !total || total > 12) return null;
  // The one being answered gets a ring; a picture game's count (pairs found) has no "current".
  const current = ASKS.has(view.type) ? done : -1;
  return (
    <ol className="game-dots" aria-hidden="true">
      {Array.from({ length: total }, (_, i) => (
        <li key={i} className={i < done ? "is-done" : i === current ? "is-current" : undefined} />
      ))}
    </ol>
  );
}

/**
 * A pattern to continue, as pictures in a row (red, blue, red, …), each with
 * its word under it for anyone who cannot tell the colours apart, and a
 * dashed "?" where the answer goes. Read out as the words, in order.
 */
function PatternRow({ steps }: { steps: GameOption[] }) {
  return (
    <ol className="game-sequence" aria-label={`The pattern: ${steps.map((s) => s.label).join(", ")}, then what?`}>
      {steps.map((step) => {
        const src = mediaUrl(step.image_url);
        return (
          <li key={step.id} aria-hidden="true">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            {src && <img src={src} alt="" />}
            <span>{step.label}</span>
          </li>
        );
      })}
      <li className="is-next" aria-hidden="true">
        <span className="game-sequence-mark">?</span>
        <span>Next</span>
      </li>
    </ol>
  );
}
