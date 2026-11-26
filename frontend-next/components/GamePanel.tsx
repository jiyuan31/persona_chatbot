"use client";

import { LoadingLine } from "./LoadingLine";
import { useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Celebration } from "./Celebration";
import { PlantPicture } from "./PlantPicture";
import { isMenuIconName, MenuIcon } from "./MenuIcons";
import { setActiveGame } from "@/lib/activeGame";
import { DAILY_PUZZLE_ID, doneToday, localDate, markDoneToday } from "@/lib/dailyPuzzle";
import { APP_LOCALE } from "@/lib/dates";
import { api, ApiError } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import { mediaUrl } from "@/lib/media";
import type { GameAction, GameDefinition, GameLevel, GameOption, GameSession, GameView } from "@/lib/types";
import { ReportProblem } from "./ReportProblem";
import { AlbumCard, StickerNews } from "./StickerAlbums";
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

const gameRowId = (gameId: string) => `game-row-${gameId}`;

/** The list of games: name and one line each. Choosing one opens its details. */
function GameMenu({
  games,
  busy,
  onChoose,
  onPlayDaily,
}: {
  games: UseQueryResult<{ games: GameDefinition[] }>;
  busy: boolean;
  onChoose: (g: GameDefinition) => void;
  onPlayDaily: (g: GameDefinition) => void;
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
  const enabled = games.data.games.filter((g) => g.enabled);
  // Today's puzzle has its own card above the list, not a row in it.
  const daily = enabled.find((g) => g.id === DAILY_PUZZLE_ID);
  const list = enabled.filter((g) => g.id !== DAILY_PUZZLE_ID);
  if (!enabled.length) return <p className="empty">There are no games available right now.</p>;

  return (
    <>
      {daily && <DailyPuzzleCard game={daily} busy={busy} onPlay={() => onPlayDaily(daily)} />}
      <AlbumCard />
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
    </>
  );
}

/**
 * Today's puzzle, above the list: the date, what it is, and one button that
 * starts it straight away (it has no levels to choose). Once done on this
 * device it says so and invites the player back tomorrow; it can still be
 * played again. No streak to keep or lose.
 */
function DailyPuzzleCard({ game, busy, onPlay }: { game: GameDefinition; busy: boolean; onPlay: () => void }) {
  const icon = mediaUrl(game.icon_url);
  // Read after mounting: storage is not there on the server render.
  const [done, setDone] = useState(false);
  useEffect(() => setDone(doneToday()), []);
  // The weekday is enough: the card is always today's. With the day and
  // month too ("Wednesday 25 November") it wrapped onto a line of its own.
  const today = new Date().toLocaleDateString(APP_LOCALE, { weekday: "long" });
  return (
    <section className={done ? "daily-puzzle is-done" : "daily-puzzle"} aria-labelledby="daily-puzzle-title">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {icon && <img src={icon} alt="" width={64} height={64} />}
      <div className="daily-puzzle-text">
        <h4 id="daily-puzzle-title">
          {game.title} <span className="daily-puzzle-date">{today}</span>
        </h4>
        <p>
          {done ? (
            <>
              <MenuIcon name="check" /> Done for today. A new one tomorrow.
            </>
          ) : (
            game.description
          )}
        </p>
      </div>
      <button className={done ? "btn" : "btn btn-primary"} disabled={busy} onClick={onPlay}>
        {done ? "Play again" : "Play today’s puzzle"}
      </button>
    </section>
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
      <BestScores game={game} />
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
                <OptionBody
                  icon={isMenuIconName(level.icon) ? level.icon : undefined}
                  title={level.label}
                  description={level.description}
                />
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
 * "Your best so far": one score per level or topic played, as something to
 * beat. Nothing until a game has been played to the end, and no streak.
 */
function BestScores({ game }: { game: GameDefinition }) {
  const bests = useQuery(pageQueries.gameBests);
  const mine = (bests.data ?? []).filter((b) => b.game_id === game.id);
  if (!mine.length) return null;
  const levelName = (key: string) =>
    game.levels?.find((level) => Object.values(level.preferences ?? {}).includes(key))?.label ?? null;
  return (
    <p className="game-bests">
      <MenuIcon name="star" />
      <span>
        <strong>Your best so far:</strong>{" "}
        {mine
          .map((b) => {
            const name = b.key ? levelName(b.key) : null;
            return `${name ? `${name} ` : ""}${b.right} of ${b.total}`;
          })
          .join(" · ")}
      </span>
    </p>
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

/**
 * A looked-after thing's needs (My Garden's water, sunlight, happiness) as
 * rows of dots: filled for each level reached. Read out as "Water: 3 of 5".
 */
function Meters({ meters }: { meters: NonNullable<GameView["meters"]> }) {
  // With words (My Garden): a picture before each need and a word after its
  // dots, in four columns lined up across the rows.
  const worded = meters.some((m) => m.word);
  return (
    <ul className={worded ? "game-meters with-words" : "game-meters"}>
      {meters.map((m) => {
        const src = mediaUrl(m.icon_url);
        return (
          // Each need its own colour (water blue, sunlight yellow, plant food
          // green); one that is low says so in words, with a soft amber edge
          // on its empty dots: never red, and never only colour.
          <li key={m.label} className={`${m.colour ? `meter-${m.colour}` : ""}${m.low ? " is-low" : ""}`}>
            {worded &&
              (src ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img className="game-meter-icon" src={src} alt="" />
              ) : (
                <span />
              ))}
            <span className="game-meter-label">
              {m.label}
              {m.low && !m.word && <span className="game-meter-low"> · a little low</span>}
            </span>
            <span
              className="game-meter-dots"
              role="img"
              aria-label={`${m.value} of ${m.max}${m.word ? `, ${m.word.toLowerCase()}` : m.low ? ", a little low" : ""}`}
            >
              {Array.from({ length: m.max }, (_, i) => (
                <span key={i} className={i < m.value ? "is-on" : undefined} />
              ))}
            </span>
            {worded && (
              <span className="game-meter-word" aria-hidden="true">
                {m.word}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/**
 * My Garden's plant screen: a wide windowsill whose sky follows the player's
 * time of day, the plant standing on the sill (with its visitors and
 * effects), and a wooden plaque beside it with the plant's name, how it is
 * and its needs. On a phone the plaque goes under the scene.
 */
function GardenScene({ view, plant }: { view: GameView; plant: React.ReactNode }) {
  const [title, ...status] = view.message.split("\n");
  return (
    <div className="garden-stage">
      <div className="garden-scene" style={{ backgroundImage: `url("${mediaUrl(view.image_backdrop)}")` }}>
        {plant}
      </div>
      <div className="garden-plaque">
        <p className="game-message game-question game-title-status">
          <span className="game-title">{title}</span>
          {status.length > 0 && <span className="game-status">{status.join(" ")}</span>}
        </p>
        {view.meters && view.meters.length > 0 && <Meters meters={view.meters} />}
      </div>
    </div>
  );
}

/**
 * What earlier play has kept (My Garden's picked flowers): a row of small
 * pictures, each with its name and, under it, what and when. While empty,
 * it says what will appear there.
 */
function Shelf({ view }: { view: GameView }) {
  const items = view.shelf ?? [];
  const scene = mediaUrl(view.shelf_scene);
  if (scene) return <Greenhouse view={view} items={items} scene={scene} />;
  return (
    <section className="game-shelf" aria-labelledby="game-shelf-title">
      <h4 id="game-shelf-title">{view.shelf_title}</h4>
      {items.length === 0 ? (
        <p className="game-shelf-empty">{view.shelf_empty}</p>
      ) : (
        <ul>
          {items.map((item) => {
            const src = mediaUrl(item.image_url);
            return (
              <li key={item.id}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {src && <img src={src} alt="" />}
                <span className="game-shelf-name">{item.label}</span>
                {item.description && <span className="game-shelf-detail">{item.description}</span>}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

// The greenhouse picture is 480 x 320: shelves' tops at these heights, four
// places along each, and a plant picture drawn this size, its pot's base
// 220/240 of the way down it.
const GREENHOUSE = { width: 480, height: 320, shelves: [170, 280], places: [75, 185, 295, 405], pot: 104 };
export const GREENHOUSE_HOLDS = GREENHOUSE.shelves.length * GREENHOUSE.places.length;

/** Where the nth thing on a greenhouse page stands, as percentages of the picture. */
export function greenhousePlace(n: number): { left: number; top: number; labelLeft: number; labelTop: number } {
  const { width, height, shelves, places, pot } = GREENHOUSE;
  const shelf = shelves[Math.floor(n / places.length)];
  const x = places[n % places.length];
  return {
    left: ((x - pot / 2) / width) * 100,
    top: ((shelf - pot * (220 / 240)) / height) * 100,
    labelLeft: (x / width) * 100,
    labelTop: ((shelf + 12) / height) * 100,
  };
}

/**
 * My Garden's greenhouse: every flower picked, potted on its shelves in the
 * order they were picked, each with a label (its name and the day). Eight to
 * a greenhouse; more and there are pages, opening on the newest. Screen
 * readers get the same as a list.
 */
function Greenhouse({ view, items, scene }: { view: GameView; items: GameOption[]; scene: string }) {
  const pages = Math.max(1, Math.ceil(items.length / GREENHOUSE_HOLDS));
  const [page, setPage] = useState(pages - 1);
  // A new flower (or a new greenhouse) opens the newest page.
  useEffect(() => setPage(pages - 1), [pages, items.length]);
  const shown = items.slice(page * GREENHOUSE_HOLDS, (page + 1) * GREENHOUSE_HOLDS);
  return (
    <section className="game-shelf game-greenhouse" aria-labelledby="game-shelf-title">
      <div className="greenhouse-head">
        <h4 id="game-shelf-title">{view.shelf_title}</h4>
        {pages > 1 && (
          <div className="greenhouse-pages" role="group" aria-label="Greenhouses">
            <button
              className="btn btn-quiet"
              disabled={page === 0}
              onClick={() => setPage((p) => p - 1)}
              aria-label="Earlier greenhouse"
            >
              ◀
            </button>
            <span>
              Greenhouse {page + 1} of {pages}
            </span>
            <button
              className="btn btn-quiet"
              disabled={page === pages - 1}
              onClick={() => setPage((p) => p + 1)}
              aria-label="Later greenhouse"
            >
              ▶
            </button>
          </div>
        )}
      </div>
      <div className="greenhouse-scene" aria-hidden="true">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img className="greenhouse-backdrop" src={scene} alt="" />
        {shown.map((item, n) => {
          const at = greenhousePlace(n);
          const src = mediaUrl(item.image_url);
          return (
            <span key={item.id}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {src && <img className="greenhouse-pot" src={src} alt="" style={{ left: `${at.left}%`, top: `${at.top}%` }} />}
              <span className="greenhouse-label" style={{ left: `${at.labelLeft}%`, top: `${at.labelTop}%` }}>
                {item.label}
                {item.caption && <small>{item.caption}</small>}
              </span>
            </span>
          );
        })}
        {items.length === 0 && <span className="greenhouse-empty">{view.shelf_empty}</span>}
      </div>
      {/* The same, for screen readers. */}
      {shown.length > 0 && (
        <ul className="sr-only">
          {shown.map((item) => (
            <li key={item.id}>
              {item.label}: {item.description}
            </li>
          ))}
        </ul>
      )}
      {items.length === 0 && <p className="sr-only">{view.shelf_empty}</p>}
    </section>
  );
}

/** Screens whose message is the question to answer: shown larger, as the thing to respond to. */
// My Garden's seed packets: each coloured all over in its flower's shade
// (light to deeper), keyed by option id ("seed:poppy").
const PACKET_COLOURS: Record<string, [string, string]> = {
  sunflower: ["#f6d36b", "#e9b23a"],
  poppy: ["#ee8a7e", "#d9574b"],
  daisy: ["#bfe0a6", "#8dc26f"],
  rose: ["#f2a9bb", "#de7590"],
  bluebell: ["#b3bdf0", "#8593e0"],
  marigold: ["#f8bd74", "#ee9a3c"],
  surprise: ["#a37ad1", "#7a4fa6"],
};
// A slight lean each, so they stand like real packets, not a grid of cards.
const PACKET_TILTS = ["-1.5deg", "1deg", "-0.5deg", "1.5deg", "1deg", "-1deg", "0.5deg"];

export function packetColours(optionId: string): [string, string] {
  return PACKET_COLOURS[optionId.replace(/^seed:/, "")] ?? ["#e8dcc0", "#cdb98f"];
}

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

/** Cards never get smaller than this to fit: below it the page scrolls instead. */
const MIN_CARD = 96;
/** A board square (a nought or a cross): still a comfortable target. */
const MIN_SQUARE = 44;
/** A letter in a word search: smaller, so Harder's 10 rows fit a laptop
    screen with the buttons under it, and still well above the 24px minimum
    target size in the accessibility guidelines (WCAG 2.2). */
const MIN_LETTER = 36;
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

/**
 * The widest the board can be with all of it, and the buttons under it, in
 * view without scrolling: the scroll area's height less what is above and
 * below the board, shared between the rows of square cards. Measured again
 * when the window (the scroll area) changes size. Null on a phone, where the
 * board takes three across and scrolls, or before it is measured.
 */
function useBoardFit(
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

function GameInput({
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
  const [text, setText] = useState("");
  // Word Unscramble's letter tiles. picked[k] is the tile tapped for the k-th
  // letter of the answer (-1 where it was typed), so the tapped tile is the
  // one that fades when a word has the same letter twice.
  const [picked, setPicked] = useState<number[]>([]);
  const tiles = view.type === "text_input" ? view.options.map((o) => o.label) : [];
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

  if (isBoard) {
    return <Board view={view} busy={busy} onChoose={choose} boardRef={boardRef} fit={fit} />;
  }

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

  // My Garden's seed screen: paper seed packets standing in a wooden seed box.
  if (view.type === "image_choice" && view.ongoing) {
    const rows = [view.options.slice(0, 4), view.options.slice(4)].filter((r) => r.length);
    return (
      <div className="seed-box">
        <span className="seed-box-sign" aria-hidden="true">
          Seeds
        </span>
        {rows.map((row, r) => (
          <div className="seed-box-row" key={r}>
            {row.map((o, i) => {
              const src = mediaUrl(o.image_url);
              const [c1, c2] = packetColours(o.id);
              return (
                <button
                  key={o.id}
                  className={o.id === "seed:surprise" ? "seed-packet is-surprise" : "seed-packet"}
                  disabled={busy || o.disabled}
                  onClick={() => choose(o)}
                  // Only the name on the packet; a note ("A mystery seed") is
                  // still read out, without making its row taller.
                  aria-label={o.description ? `${o.label}: ${o.description}` : undefined}
                  style={
                    {
                      "--c1": c1,
                      "--c2": c2,
                      "--tilt": PACKET_TILTS[(r * 4 + i) % PACKET_TILTS.length],
                    } as React.CSSProperties
                  }
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  {src && <img src={src} alt="" />}
                  <span className="seed-packet-name">{o.label}</span>
                </button>
              );
            })}
          </div>
        ))}
      </div>
    );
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
