import { useEffect, useState } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { LoadingLine } from "../LoadingLine";
import { MenuIcon } from "../MenuIcons";
import { ReportProblem } from "../ReportProblem";
import { AlbumCard } from "../StickerAlbums";
import { DAILY_PUZZLE_ID, doneToday } from "@/lib/dailyPuzzle";
import { APP_LOCALE } from "@/lib/dates";
import { mediaUrl } from "@/lib/media";
import type { GameDefinition } from "@/lib/types";

/** A game's row in the list, by id: focus goes back to it from the game's page. */
export const gameRowId = (gameId: string) => `game-row-${gameId}`;

/** The list of games: name and one line each. Choosing one opens its details. */
export function GameMenu({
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
