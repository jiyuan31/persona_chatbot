"use client";

import { LoadingLine } from "./LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { MenuIcon } from "./MenuIcons";
import { setActiveGame } from "@/lib/activeGame";
import { DAILY_PUZZLE_ID, localDate, markDoneToday } from "@/lib/dailyPuzzle";
import { api, ApiError } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import type { GameAction, GameDefinition, GameLevel, GameSession } from "@/lib/types";
import { ReportProblem } from "./ReportProblem";
import { GameDetails } from "./games/GameDetails";
import { GameMenu, gameRowId } from "./games/GameMenu";
import { GameScreen } from "./games/GameScreen";
import { FINISHED } from "./games/gameShared";

// The game's own screens are in components/games: the list (GameMenu), a
// game's page (GameDetails) and the game being played (GameScreen, with
// GameInput, Board, TextAnswer and Garden under it).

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

  const queryClient = useQueryClient();
  const apply = (s: GameSession) => {
    setSession(s);
    // An ongoing game (My Garden) is not "a game in progress": it opens again
    // from its own row, and must not take the one slot a quiz is resumed from.
    if (!s.view.ongoing) setActiveGame(conversationId, FINISHED.has(s.status) ? null : s.session_id);
    // A finished game may be a new best: the game's page shows it next time.
    if (s.status === "completed") {
      queryClient.invalidateQueries({ queryKey: pageQueries.gameBests.queryKey });
      queryClient.invalidateQueries({ queryKey: pageQueries.gameCollection.queryKey });
    }
    // Played to the end (not stopped early): today's card says it is done.
    if (s.game_id === DAILY_PUZZLE_ID && s.status === "completed") markDoneToday();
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
    // Today's puzzle is the player's today, not the server's.
    const preferences = game.id === DAILY_PUZZLE_ID ? { date: localDate() } : level?.preferences;
    try {
      apply(await api.startGame(game.id, conversationId, preferences));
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
          <GameMenu games={games} busy={busy} onChoose={(g) => setChosenId(g.id)} onPlayDaily={(g) => start(g)} />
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
