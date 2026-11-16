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
      {/* One way out: a game's details page goes back to the list of games. */}
      {chosen && !session && !resuming ? (
        <button className="btn btn-with-icon" onClick={backToList}>
          <MenuIcon name="back" />
          All games
        </button>
      ) : (
        onClose && (
          <button className="btn" onClick={onClose}>
            {closeLabel}
          </button>
        )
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
      ) : (
        <>
          {bar}
          {notices}
        </>
      )}

      {menu ? null : resuming ? (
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
      ) : chosen ? (
        <GameDetails game={chosen} busy={busy} onStart={start} />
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

/** One game: how to play, then a button per difficulty (or Play). */
function GameDetails({
  game,
  busy,
  onStart,
}: {
  game: GameDefinition;
  busy: boolean;
  onStart: (g: GameDefinition, level?: GameLevel) => void;
}) {
  const icon = mediaUrl(game.icon_url);
  return (
    <section className="game-details" aria-label={game.title}>
      <div className="game-details-intro">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {icon && <img src={icon} alt="" width={64} height={64} />}
        <p>{game.description}</p>
      </div>
      <h4>How to play</h4>
      <p>{game.instructions}</p>
      {game.levels?.length ? (
        // One button per difficulty, so choosing and starting is a single step.
        <div className="game-levels" role="group" aria-label={`Choose how hard ${game.title} is`}>
          {game.levels.map((level) => (
            <button
              key={level.id}
              className="btn btn-primary game-level"
              disabled={busy}
              onClick={() => onStart(game, level)}
              aria-label={`Play ${game.title}, ${level.label}: ${level.description}`}
            >
              <span>{level.label}</span>
              <span className="game-level-detail">{level.description}</span>
            </button>
          ))}
        </div>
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
    </section>
  );
}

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

  return (
    <section className="game-screen" aria-label={view.title ?? "Game"}>
      {finished && view.perfect_score && <Celebration />}
      {view.progress_text && <p className="game-progress">{view.progress_text}</p>}
      {note && (
        <p className="game-note" role="status">
          {note}
        </p>
      )}
      {/* Feedback ("That's right!", "Not a match") is read out after each move. */}
      <p className="game-message" aria-live="polite">
        {view.message}
      </p>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {image && <img className="game-image" src={image} alt={view.image_alt ?? ""} />}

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
  const choose = (o: GameOption) => onAction({ type: "choose", option_id: o.id });

  if (view.type === "card_grid") {
    return (
      <ul className="card-grid">
        {view.options.map((o) => {
          // A shown mismatch ("Not a match.") stays choosable: the next pick turns it back over.
          const done = /^(Selected|Matched)\./.test(o.description ?? "");
          const src = mediaUrl(o.image_url);
          return (
            <li key={o.id}>
              <button
                className="game-card-button"
                disabled={busy || done}
                aria-label={`${o.label}. ${o.description ?? ""}`}
                onClick={() => choose(o)}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {src && <img src={src} alt="" />}
              </button>
            </li>
          );
        })}
      </ul>
    );
  }

  if (view.type === "text_input") {
    // Options on a typed-answer screen are things to look at (e.g. scrambled letters), not choices.
    const tiles = view.options.map((o) => o.label);
    return (
      <>
        {tiles.length > 0 && (
          <>
            <p className="sr-only">The letters are {tiles.join(", ")}.</p>
            <ul className="letter-tiles" aria-hidden="true">
              {view.options.map((o) => (
                <li key={o.id}>{o.label}</li>
              ))}
            </ul>
          </>
        )}
        <form
          className="game-text"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) onAction({ type: "submit_text", text: text.trim() });
            setText("");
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
          {/* Typed answers pass the safety check first, which takes a few seconds. */}
          <button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>
            {busy ? "Checking…" : "Send answer"}
          </button>
        </form>
      </>
    );
  }

  // choice and image_choice
  return (
    <div className={view.type === "image_choice" ? "game-options image-options" : "game-options"}>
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
