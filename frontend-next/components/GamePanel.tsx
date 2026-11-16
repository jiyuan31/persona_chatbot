"use client";

import { LoadingLine } from "./LoadingLine";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Celebration } from "./Celebration";
import { MenuIcon } from "./MenuIcons";
import { setActiveGame } from "@/lib/activeGame";
import { api, ApiError } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import { mediaUrl } from "@/lib/media";
import type { GameAction, GameDefinition, GameLevel, GameOption, GameSession, GameView } from "@/lib/types";
import { ReportProblem } from "./ReportProblem";
import { OptionBody } from "./SessionStart";

type Props = {
  /** null on the Games page: the game belongs to no conversation. */
  conversationId: string | null;
  /** Reopen this unfinished session instead of showing the menu. */
  resumeSessionId?: string | null;
  /** Omitted on the Games page, whose header and sidebar already lead away. */
  onClose?: () => void;
  /** The close button's words: "Back to chat" inside a conversation. */
  closeLabel?: string;
};

const FINISHED = new Set(["completed", "cancelled"]);

/**
 * Game menu and player. Games belong to a conversation (the backend records
 * them there). The backend owns all game rules; this only renders its views
 * and sends the user's actions.
 */
export function GamePanel({ conversationId, resumeSessionId, onClose, closeLabel = "Back to chat" }: Props) {
  const [session, setSession] = useState<GameSession | null>(null);
  const [resuming, setResuming] = useState(Boolean(resumeSessionId));
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [safety, setSafety] = useState<string | null>(null);
  // The game whose details page is open; null shows the list of games.
  const [chosenId, setChosenId] = useState<string | null>(null);
  // Leaving a details page puts focus back on that game in the list.
  const returnTo = useRef<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const games = useQuery(pageQueries.games);
  const chosen = games.data?.games.find((g) => g.id === chosenId && g.enabled) ?? null;

  useEffect(() => {
    if (!resumeSessionId) return;
    let cancelled = false;
    api
      .gameSession(resumeSessionId)
      .then((s) => {
        if (cancelled) return;
        if (FINISHED.has(s.status)) setActiveGame(conversationId, null);
        else setSession(s);
      })
      .catch(() => {
        if (cancelled) return;
        setActiveGame(conversationId, null);
        setNotice("That game could not be reopened. You can start a new one.");
      })
      .finally(() => !cancelled && setResuming(false));
    return () => {
      cancelled = true;
    };
  }, [resumeSessionId, conversationId]);

  // Move focus to the heading when the panel opens, a game's details open or a
  // new game starts; back on the list, to the game the user came from.
  const sessionId = session?.session_id;
  useEffect(() => {
    if (resuming) return;
    const back = returnTo.current;
    returnTo.current = null;
    const row = back ? document.getElementById(gameRowId(back)) : null;
    (row ?? heading.current)?.focus();
  }, [sessionId, resuming, chosenId]);

  const apply = (s: GameSession) => {
    setSession(s);
    setActiveGame(conversationId, FINISHED.has(s.status) ? null : s.session_id);
    // Each response replaces the last message: a caution note lasts one question.
    setSafety(s.safety_message ?? null);
  };
  // A safety message on a paused game is an alert; on a game that carries on
  // (a CAUTION result) it is a gentle note above the next question.
  const paused = session?.status === "paused";

  const start = async (game: GameDefinition, level?: GameLevel) => {
    setBusy(true);
    setNotice(null);
    setSafety(null);
    try {
      apply(await api.startGame(game.id, conversationId, level?.preferences));
    } catch {
      setNotice("I couldn’t start that game just now. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const act = async (action: GameAction) => {
    if (!session) return;
    setBusy(true);
    setNotice(null);
    try {
      apply(await api.gameAction(session.session_id, action));
    } catch (err) {
      const e = err as ApiError;
      setNotice(
        e.status === 503
          ? "Typed answers are unavailable right now. Please choose another option or try later."
          : "I couldn’t update the game just now. Please try again.",
      );
    } finally {
      setBusy(false);
    }
  };

  const backToMenu = () => {
    setSession(null);
    setChosenId(null);
    setSafety(null);
    setNotice(null);
  };

  const backToList = () => {
    returnTo.current = chosenId;
    setChosenId(null);
    setNotice(null);
  };

  // The list of games is a box like the other pages' lists; a game's own
  // screens (details, playing) keep the plain bar.
  const menu = !resuming && !session && !chosen;
  // A game's details page: a box like the list's, with its own heading.
  const details = !resuming && !session ? chosen : null;
  const bar = (
    <div className="game-bar">
      {menu ? (
        <div className="memory-group-title">
          <span className="memory-group-icon" aria-hidden="true">
            <MenuIcon name="games" />
          </span>
          <div>
            <h3 ref={heading} tabIndex={-1}>
              Choose a game
            </h3>
            <p className="memory-group-sub">Choose one to see how to play.</p>
          </div>
        </div>
      ) : (
        <h3 ref={heading} tabIndex={-1}>
          {session ? session.view.title ?? "Game" : chosen ? chosen.title : "Choose a game"}
        </h3>
      )}
      {onClose && (
        <button className="btn" onClick={onClose}>
          {closeLabel}
        </button>
      )}
    </div>
  );

  const notices = (
    <>
      {safety && paused && (
        <p className="notice error game-notice" role="alert">
          {safety}
        </p>
      )}
      {notice && (
        <p className="notice error game-notice" role="alert">
          {notice} <ReportProblem area="games" />
        </p>
      )}
    </>
  );

  return (
    <div className="messages game" aria-busy={busy}>
      {menu ? (
        <section className="memory-group memory-group-games" aria-label="Choose a game">
          {bar}
          {notices}
          <GameMenu games={games} onChoose={(g) => setChosenId(g.id)} />
        </section>
      ) : details ? (
        <>
          {notices}
          <GameDetails
            game={details}
            busy={busy}
            onStart={start}
            onBack={backToList}
            onClose={onClose}
            closeLabel={closeLabel}
            headingRef={heading}
          />
        </>
      ) : (
        <>
          {bar}
          {notices}
        </>
      )}

      {menu || details ? null : resuming ? (
        <LoadingLine className="empty">Opening your game…</LoadingLine>
      ) : session ? (
        <GameScreen
          session={session}
          note={paused ? null : safety}
          busy={busy}
          onAction={act}
          onPlayAgain={backToMenu}
          onClose={onClose}
          closeLabel={closeLabel}
        />
      ) : null}
    </div>
  );
}

const gameRowId = (gameId: string) => `game-row-${gameId}`;

/** The list of games: name and one line each. Choosing one opens its details. */
function GameMenu({
  games,
  onChoose,
}: {
  games: UseQueryResult<{ games: GameDefinition[] }>;
  onChoose: (g: GameDefinition) => void;
}) {
  if (games.isPending) return <LoadingLine className="empty">Loading games…</LoadingLine>;
  if (games.isError) {
    return (
      <div className="empty" role="alert">
        <p>Games are unavailable right now. <ReportProblem area="games" /></p>
        <button className="btn btn-primary" onClick={() => games.refetch()}>
          Try again
        </button>
      </div>
    );
  }
  const list = games.data.games.filter((g) => g.enabled);
  if (!list.length) return <p className="empty">There are no games available right now.</p>;

  return (
    <ul className="game-list">
      {list.map((g) => {
        const icon = mediaUrl(g.icon_url);
        return (
          <li key={g.id}>
            <button id={gameRowId(g.id)} className="game-row" onClick={() => onChoose(g)}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {icon && <img src={icon} alt="" width={48} height={48} />}
              <span className="game-row-text">
                <span className="game-row-title">{g.title}</span>
                <span className="game-row-description">{g.description}</span>
              </span>
              <span className="game-row-arrow" aria-hidden="true">
                <MenuIcon name="forward" />
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * One game: how to play, then a button per difficulty (or Play). A box like the
 * list of games, with the game's picture beside its name; the way back to the
 * list is a quiet button under Play, so the page has one back arrow (the
 * page's own Back), not two side by side.
 */
function GameDetails({
  game,
  busy,
  onStart,
  onBack,
  onClose,
  closeLabel,
  headingRef,
}: {
  game: GameDefinition;
  busy: boolean;
  onStart: (g: GameDefinition, level?: GameLevel) => void;
  onBack: () => void;
  onClose?: () => void;
  closeLabel: string;
  headingRef: React.RefObject<HTMLHeadingElement | null>;
}) {
  const icon = mediaUrl(game.icon_url);
  return (
    <section className="memory-group memory-group-games game-details" aria-labelledby="game-details-title">
      <div className="game-details-head">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {icon && <img src={icon} alt="" width={72} height={72} />}
        <div>
          <h3 id="game-details-title" ref={headingRef} tabIndex={-1}>
            {game.title}
          </h3>
          <p className="memory-group-sub">{game.description}</p>
        </div>
      </div>
      <h4>How to play</h4>
      <p>{game.instructions}</p>
      {game.levels?.length ? (
        // One row per level, like the start screen's: choosing one starts the
        // game, and the lead says so (three dark buttons in a two-column grid
        // left one alone and did not say that a choice starts play).
        <>
          <p className="game-levels-lead" id="game-levels-lead">
            {game.levels_prompt ?? "Choose a level to start:"}
          </p>
          {/* data-count: all in one row where they fit, otherwise all stacked (layout.css). */}
          <div
            className="game-levels"
            role="group"
            aria-labelledby="game-levels-lead"
            data-count={game.levels.length}
          >
            {game.levels.map((level) => (
              <button
                key={level.id}
                className="btn privacy-option"
                disabled={busy}
                onClick={() => onStart(game, level)}
                aria-label={`Play ${game.title}, ${level.label}: ${level.description}`}
              >
                <OptionBody title={level.label} description={level.description} />
              </button>
            ))}
          </div>
        </>
      ) : (
        <button
          className="btn btn-primary game-play"
          disabled={busy}
          onClick={() => onStart(game)}
          aria-label={`Play ${game.title}`}
        >
          Play
        </button>
      )}
      <div className="game-details-other">
        <button className="btn btn-quiet" onClick={onBack}>
          Choose another game
        </button>
        {onClose && (
          <button className="btn btn-quiet" onClick={onClose}>
            {closeLabel}
          </button>
        )}
      </div>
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

/** Screens whose message is the question to answer: shown larger, as the thing to respond to. */
const ASKS = new Set<GameView["type"]>(["choice", "image_choice", "text_input"]);

function GameScreen({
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
  const finished = FINISHED.has(status) || view.type === "summary";
  const image = mediaUrl(view.image_url);
  // A picture to talk about together (Memory Lane's): no result to show.
  const talk = (view.talking_points?.length ?? 0) > 0;
  // A question with answers below it: the result and the question keep a
  // fixed height (and a picture, Sort It Out's, a fixed size), so the
  // answers stay put.
  const steady = (ASKS.has(view.type) || view.type === "card_grid") && !finished && !talk;
  const picture = image && (
    // eslint-disable-next-line @next/next/no-img-element
    <img className="game-image" src={image} alt={view.image_alt ?? ""} />
  );
  // A picture board's results and instructions are one line each.
  const board = view.type === "card_grid";
  const feedback = view.feedback && (
    <p className={view.feedback_correct ? "game-feedback is-right" : "game-feedback"}>
      {view.feedback_correct && <MenuIcon name="check" />}
      <span>{view.feedback}</span>
    </p>
  );

  return (
    <section className="game-screen" aria-label={view.title ?? "Game"}>
      {finished && view.perfect_score && <Celebration />}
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
        {steady && picture ? (
          // Sort It Out: the picture with its name and question beside it,
          // so the picture, the question and both answers fit a laptop screen.
          <div className="game-picture-row">
            {picture}
            <p className="game-message game-question">{view.message}</p>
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
          <GameInput view={view} busy={busy} onAction={onAction} />
          {/* Below a line and quieter than the answers above, so none is
              taken for one more answer; End game in red. */}
          <div className="game-controls game-controls-play">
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
        </>
      )}
    </section>
  );
}

/**
 * Which letter tiles the answer has used: each letter in the box takes a
 * matching tile, the one tapped for it if there is one, else the first free
 * one (so typed letters fade tiles too). Letters not among the tiles take none.
 */
export function usedTiles(tiles: string[], text: string, picked: number[]): Set<number> {
  const used = new Set<number>();
  Array.from(text.toUpperCase()).forEach((ch, k) => {
    const free = (j: number) => !used.has(j) && tiles[j]?.toUpperCase() === ch;
    const tapped = picked[k];
    const j = tapped !== undefined && free(tapped) ? tapped : tiles.findIndex((_, n) => free(n));
    if (j >= 0) used.add(j);
  });
  return used;
}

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
const MIN_CARD = 96;

/**
 * The widest the board can be with all of it, and the buttons under it, in
 * view without scrolling: the scroll area's height less what is above and
 * below the board, shared between the rows of square cards. Measured again
 * when the window (the scroll area) changes size. Null on a phone, where the
 * board takes three across and scrolls, or before it is measured.
 */
function useBoardFit(ref: React.RefObject<HTMLUListElement | null>, cols: number, rows: number): number | null {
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
      setFit(Math.max(MIN_CARD, card) * cols + (cols - 1) * gap);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(scroller);
    return () => observer.disconnect();
  }, [ref, cols, rows]);
  return fit;
}

function GameInput({
  view,
  busy,
  onAction,
}: {
  view: GameView;
  busy: boolean;
  onAction: (a: GameAction) => void;
}) {
  const [text, setText] = useState("");
  // Word Unscramble's letter tiles. picked[k] is the tile tapped for the k-th
  // letter of the answer (-1 where it was typed), so the tapped tile is the
  // one that fades when a word has the same letter twice.
  const [picked, setPicked] = useState<number[]>([]);
  const tiles = view.type === "text_input" ? view.options.map((o) => o.label) : [];
  const boardRef = useRef<HTMLUListElement>(null);
  const cols = boardColumns(view.options.length);
  const fit = useBoardFit(boardRef, view.type === "card_grid" ? cols : 0, Math.ceil(view.options.length / cols));
  const used = usedTiles(tiles, text, picked);
  const tilesRef = useRef<HTMLDivElement>(null);
  const sendRef = useRef<HTMLButtonElement>(null);
  // After a tap, Remove last letter or Clear: the tile to move focus on from
  // when the button pressed has faded or gone, so a keyboard user is not left
  // at the top of the page.
  const refocusFrom = useRef<number | null>(null);
  useEffect(() => {
    const from = refocusFrom.current;
    if (from === null) return;
    refocusFrom.current = null;
    const active = document.activeElement as HTMLButtonElement | null;
    if (active && active !== document.body && !active.disabled) return;
    const buttons = Array.from(tilesRef.current?.querySelectorAll("button") ?? []);
    const next = [...buttons.slice(from), ...buttons.slice(0, from)].find((b) => !b.disabled);
    (next ?? sendRef.current)?.focus();
  }, [text]);
  const choose = (o: GameOption) => onAction({ type: "choose", option_id: o.id });

  if (view.type === "card_grid") {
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

  if (view.type === "text_input") {
    // On a typed-answer screen the options are the scrambled letters: tap one to
    // add it to the answer (easier than typing on a tablet), or type the word.
    // Tapping adds to whatever is in the box, typed or tapped.
    const addTile = (i: number) => {
      const next = picked.slice(0, text.length);
      while (next.length < text.length) next.push(-1);
      setPicked([...next, i]);
      // Lower case after typed lower case, so "riv" + E reads "rive".
      const lower = text !== "" && text === text.toLowerCase();
      setText(text + (lower ? tiles[i].toLowerCase() : tiles[i]));
      refocusFrom.current = i + 1;
    };
    const removeLast = () => {
      setText(text.slice(0, -1));
      refocusFrom.current = 0;
    };
    const clear = () => {
      setPicked([]);
      setText("");
    };
    return (
      <>
        {tiles.length > 0 && (
          <>
            {/* Said on screen: tiles alone do not look tappable to everyone. */}
            <p className="letter-tiles-hint" id="letter-tiles-help">
              <span className="sr-only">The letters are {tiles.join(", ")}. </span>
              Tap the letters in order to spell the word, or type it below.
            </p>
            <div className="letter-tiles" role="group" aria-labelledby="letter-tiles-help" ref={tilesRef}>
              {tiles.map((letter, i) => (
                <button
                  key={i}
                  type="button"
                  className="letter-tile"
                  disabled={busy || used.has(i)}
                  aria-label={`Add ${letter}`}
                  onClick={() => addTile(i)}
                >
                  {letter}
                </button>
              ))}
            </div>
          </>
        )}
        <form
          className="game-text"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) onAction({ type: "submit_text", text: text.trim() });
            clear();
          }}
        >
          <label htmlFor="game-answer" className="sr-only">
            Your answer
          </label>
          {view.input_multiline ? (
            // Longer answers in people's own words: normal spellcheck, Enter adds a new line.
            <textarea
              id="game-answer"
              className="text-input game-textarea"
              rows={4}
              value={text}
              maxLength={2000}
              placeholder={view.input_placeholder ?? "Type your answer"}
              onChange={(e) => setText(e.target.value)}
            />
          ) : (
            <input
              id="game-answer"
              className="text-input"
              value={text}
              maxLength={2000}
              placeholder={view.input_placeholder ?? "Type your answer"}
              // Answers are single words: no autocorrect or suggestions changing them.
              autoComplete="off"
              autoCorrect="off"
              spellCheck={false}
              onChange={(e) => setText(e.target.value)}
            />
          )}
          {/* While building from the tiles: take back the last letter, or start again. */}
          {tiles.length > 0 && text && (
            <div className="letter-tile-actions">
              <button type="button" className="btn btn-quiet" disabled={busy} onClick={removeLast}>
                Remove last letter
              </button>
              <button
                type="button"
                className="btn btn-quiet"
                disabled={busy}
                onClick={() => {
                  clear();
                  refocusFrom.current = 0;
                }}
              >
                Clear
              </button>
            </div>
          )}
          {/* Typed answers pass the safety check first, which takes a few seconds. */}
          <button type="submit" className="btn btn-primary" disabled={busy || !text.trim()} ref={sendRef}>
            {busy ? "Checking…" : "Send answer"}
          </button>
        </form>
      </>
    );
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

  // choice and image_choice
  return (
    <div
      className={
        view.type === "image_choice"
          ? "game-options image-options"
          : // A picture to put in one of two groups (Sort It Out).
            view.image_url && view.options.length === 2
            ? "game-options two-groups"
            : "game-options"
      }
    >
      {view.options.map((o) => {
        const src = mediaUrl(o.image_url);
        return (
          <button key={o.id} className="btn game-option" disabled={busy} onClick={() => choose(o)}>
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
