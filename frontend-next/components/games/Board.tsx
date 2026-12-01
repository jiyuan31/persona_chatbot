import { useEffect, useState } from "react";
import { MenuIcon } from "../MenuIcons";
import { mediaUrl } from "@/lib/media";
import type { GameOption, GameView } from "@/lib/types";

// Grids of squares: a board game's or a word search's board, and Picture
// Matching's cards, sized so the whole grid and the buttons under it fit.

/**
 * Columns for a board of picture cards, so every row is full: 4 cards in two
 * rows of 2, 6 in two of 3, 10 in two of 5. Never more than 5 across, so the
 * cards stay large; a count no width divides evenly takes 4.
 */
export function boardColumns(cards: number): number {
  // Two rows when they fit (up to 10 cards), else the widest even split.
  if (cards % 2 === 0 && cards >= 4 && cards <= 10) return cards / 2;
  return [5, 4, 3].find((cols) => cards % cols === 0) ?? 4;
}

/** Cards never get smaller than this to fit: below it the page scrolls instead. */
export const MIN_CARD = 96;
/** A board square (a nought or a cross): still a comfortable target. */
export const MIN_SQUARE = 44;
/** A letter in a word search: smaller, so Harder's 10 rows fit a laptop
    screen with the buttons under it, and still well above the 24px minimum
    target size in the accessibility guidelines (WCAG 2.2). */
export const MIN_LETTER = 36;
/** A cross or a nought, drawn the same size, in the square's colour. */
function BoardMark({ mark }: { mark: "X" | "O" }) {
  return (
    <svg className="board-mark" viewBox="0 0 100 100" aria-hidden="true">
      {mark === "X" ? (
        <path d="M22 22 L78 78 M78 22 L22 78" />
      ) : (
        <circle cx="50" cy="50" r="30" />
      )}
    </svg>
  );
}

/**
 * A board: the list of things to find (a word search's words, each ticked
 * when found), then the grid of squares, each a large button read out by
 * where it is and what is on it. Finished boards are shown, not played.
 */
export function Board({
  view,
  busy,
  onChoose,
  boardRef,
  fit,
}: {
  view: GameView;
  busy: boolean;
  onChoose?: (o: GameOption) => void;
  boardRef?: React.RefObject<HTMLUListElement | null>;
  fit?: number | null;
}) {
  const cols = view.board_columns ?? 3;
  return (
    // With a list of words: the list beside the grid where there is room.
    <div className={view.checklist?.length ? "board-layout has-list" : "board-layout"}>
      {view.checklist && view.checklist.length > 0 && (
        <div className="board-words">
          <p className="board-words-title" id="board-words-title">
            Words to find
          </p>
          <ul className="board-checklist" aria-labelledby="board-words-title">
            {view.checklist.map((item) => {
              const found = item.state === "matched";
              return (
                <li key={item.id} className={found ? "is-found" : undefined}>
                  {found && <MenuIcon name="check" />}
                  <span>{item.label}</span>
                  {found && <span className="sr-only"> (found)</span>}
                </li>
              );
            })}
          </ul>
          {/* Which ways the words run: players did not look corner to corner until told. */}
          {view.checklist_note && <p className="board-words-note">{view.checklist_note}</p>}
        </div>
      )}
      <ul
        ref={boardRef}
        className={cols > 4 ? "game-board is-letters" : "game-board"}
        style={{ "--cols": cols, ...(fit ? { "--fit": `${fit}px` } : {}) } as React.CSSProperties}
      >
        {view.options.map((cell) => (
          <li key={cell.id}>
            <button
              className={cell.state ? `board-square is-${cell.state}` : "board-square"}
              disabled={!onChoose || busy || cell.disabled}
              aria-label={cell.description ?? cell.label}
              aria-pressed={cell.state === "selected" ? true : undefined}
              data-mark={cols <= 4 ? cell.label || undefined : undefined}
              onClick={() => onChoose?.(cell)}
            >
              {/* Noughts and crosses draws its marks (the font's ○ came out half
                  the size of its ✕); the letters X and O are only read out. */}
              {cols <= 4 && (cell.label === "X" || cell.label === "O") ? (
                <BoardMark mark={cell.label} />
              ) : (
                <span aria-hidden="true">{cell.label}</span>
              )}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Picture Matching's cards: face down, turned over, or matched with a tick. */
export function CardGrid({
  view,
  busy,
  onChoose,
  boardRef,
  cols,
  fit,
}: {
  view: GameView;
  busy: boolean;
  onChoose: (o: GameOption) => void;
  boardRef: React.RefObject<HTMLUListElement | null>;
  cols: number;
  fit: number | null;
}) {
  const choose = onChoose;
  return (
    <ul
      ref={boardRef}
      className="card-grid"
      style={{ "--cols": cols, ...(fit ? { "--fit": `${fit}px` } : {}) } as React.CSSProperties}
    >
      {view.options.map((o) => {
        // An older backend says the state only in words.
        const state =
          o.state ??
          (/^Matched\./.test(o.description ?? "")
            ? "matched"
            : /^Selected\./.test(o.description ?? "")
              ? "selected"
              : null);
        // A shown mismatch stays choosable: the next pick turns it back over.
        const done = state === "selected" || state === "matched";
        const src = mediaUrl(o.image_url);
        return (
          <li key={o.id}>
            <button
              className={state ? `game-card-button is-${state.replace("_", "-")}` : "game-card-button"}
              disabled={busy || done}
              aria-label={`${o.label}. ${o.description ?? ""}`}
              onClick={() => choose(o)}
            >
              {/* A face-down card's back is drawn here, so it shows at once (its
                  picture used to load a moment later, leaving blank boxes). */}
              {state === "face_down" ? (
                <span className="card-back" aria-hidden="true" />
              ) : (
                // eslint-disable-next-line @next/next/no-img-element
                src && <img src={src} alt="" />
              )}
              {state === "matched" && (
                <span className="card-badge" aria-hidden="true">
                  <MenuIcon name="check" />
                </span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * The widest the board can be with all of it, and the buttons under it, in
 * view without scrolling: the scroll area's height less what is above and
 * below the board, shared between the rows of square cards. Measured again
 * when the window (the scroll area) changes size. Null on a phone, where the
 * board takes three across and scrolls, or before it is measured.
 */
export function useBoardFit(
  ref: React.RefObject<HTMLUListElement | null>,
  cols: number,
  rows: number,
  /** The smallest cell: a picture card's, or a board square's (a letter needs less). */
  minCell: number = MIN_CARD,
): number | null {
  const [fit, setFit] = useState<number | null>(null);
  useEffect(() => {
    const grid = ref.current;
    const scroller = grid?.closest<HTMLElement>(".messages");
    const screen = grid?.closest<HTMLElement>(".game-screen");
    if (!cols || !grid || !scroller || !screen || typeof ResizeObserver === "undefined") return;
    const measure = () => {
      if (window.matchMedia("(max-width: 480px)").matches) return setFit(null);
      const gap = parseFloat(getComputedStyle(grid).rowGap) || 0;
      const box = scroller.getBoundingClientRect();
      const g = grid.getBoundingClientRect();
      // From the top of the scroll area's content, wherever it is scrolled to.
      const above = g.top - box.top + scroller.scrollTop;
      const below = screen.getBoundingClientRect().bottom - g.bottom + parseFloat(getComputedStyle(scroller).paddingBottom);
      const card = Math.floor((scroller.clientHeight - above - below - (rows - 1) * gap) / rows);
      setFit(Math.max(minCell, card) * cols + (cols - 1) * gap);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(scroller);
    return () => observer.disconnect();
  }, [ref, cols, rows, minCell]);
  return fit;
}
