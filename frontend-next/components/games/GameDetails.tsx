import { useQuery } from "@tanstack/react-query";
import { isMenuIconName, MenuIcon } from "../MenuIcons";
import { OptionBody } from "../SessionStart";
import { mediaUrl } from "@/lib/media";
import { pageQueries } from "@/lib/pageQueries";
import type { GameDefinition, GameLevel } from "@/lib/types";

/**
 * One game: how to play, then a button per difficulty (or Play). A box like the
 * list of games, with the game's picture beside its name; the way back to the
 * list is a quiet button under Play, so the page has one back arrow (the
 * page's own Back), not two side by side.
 */
export function GameDetails({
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
