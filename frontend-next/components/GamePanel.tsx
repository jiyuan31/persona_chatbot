"use client";

import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Celebration } from "./Celebration";
import { setActiveGame } from "@/lib/activeGame";
import { api, ApiError } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import { mediaUrl } from "@/lib/media";
import type { GameAction, GameDefinition, GameLevel, GameOption, GameSession, GameView } from "@/lib/types";

type Props = {
  /** null on the Games page: the game belongs to no conversation. */
  conversationId: string | null;
  /** Reopen this unfinished session instead of showing the menu. */
  resumeSessionId?: string | null;
  onClose: () => void;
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
  const heading = useRef<HTMLHeadingElement>(null);

  const games = useQuery(pageQueries.games);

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

  // Move focus into the game when it opens and when a new game starts.
  const sessionId = session?.session_id;
  useEffect(() => {
    if (!resuming) heading.current?.focus();
  }, [sessionId, resuming]);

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
    setSafety(null);
    setNotice(null);
  };

  return (
    <div className="messages game" aria-busy={busy}>
      <div className="game-bar">
        <h3 ref={heading} tabIndex={-1}>
          {session ? session.view.title ?? "Game" : "Choose a game"}
        </h3>
        <button className="btn" onClick={onClose}>
          {closeLabel}
        </button>
      </div>

      {safety && paused && (
        <p className="notice error game-notice" role="alert">
          {safety}
        </p>
      )}
      {notice && (
        <p className="notice error game-notice" role="alert">
          {notice}
        </p>
      )}

      {resuming ? (
        <p className="empty">Opening your game…</p>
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
      ) : (
        <GameMenu games={games} busy={busy} onStart={start} />
      )}
    </div>
  );
}

function GameMenu({
  games,
  busy,
  onStart,
}: {
  games: UseQueryResult<{ games: GameDefinition[] }>;
  busy: boolean;
  onStart: (g: GameDefinition, level?: GameLevel) => void;
}) {
  if (games.isPending) return <p className="empty">Loading games…</p>;
  if (games.isError) {
    return (
      <div className="empty" role="alert">
        <p>Games are unavailable right now.</p>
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
          <li key={g.id} className="game-card">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            {icon && <img src={icon} alt="" width={64} height={64} />}
            <div>
              <h4>{g.title}</h4>
              <p>{g.description}</p>
              <p className="hint">
                {g.instructions} About {g.estimated_minutes} minutes.
              </p>
              {g.levels?.length ? (
                // One button per difficulty, so choosing and starting is a single step.
                <div className="game-levels" role="group" aria-label={`Choose how hard ${g.title} is`}>
                  {g.levels.map((level) => (
                    <button
                      key={level.id}
                      className="btn btn-primary game-level"
                      disabled={busy}
                      onClick={() => onStart(g, level)}
                      aria-label={`Play ${g.title}, ${level.label}: ${level.description}`}
                    >
                      <span>{level.label}</span>
                      <span className="game-level-detail">{level.description}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <button
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={() => onStart(g)}
                  aria-label={`Play ${g.title}`}
                >
                  Play
                </button>
              )}
            </div>
          </li>
        );
      })}
    </ul>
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
  onClose: () => void;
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
          <button className="btn" onClick={onClose}>
            {closeLabel}
          </button>
        </div>
      ) : status === "paused" ? (
        <div className="game-controls">
          <p>The game is paused.</p>
          <button className="btn btn-primary" disabled={busy} onClick={() => onAction({ type: "resume" })}>
            Resume
          </button>
          <button className="btn" disabled={busy} onClick={() => onAction({ type: "end" })}>
            End game
          </button>
        </div>
      ) : (
        <>
          <GameInput view={view} busy={busy} onAction={onAction} />
          <div className="game-controls">
            {view.can_hint && (
              <button className="btn" disabled={busy} onClick={() => onAction({ type: "hint" })}>
                Give me a hint
              </button>
            )}
            {view.can_skip && (
              <button className="btn" disabled={busy} onClick={() => onAction({ type: "skip" })}>
                Skip
              </button>
            )}
            {view.can_pause && (
              <button className="btn" disabled={busy} onClick={() => onAction({ type: "pause" })}>
                Pause
              </button>
            )}
            {view.can_end && (
              <button className="btn" disabled={busy} onClick={() => onAction({ type: "end" })}>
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
