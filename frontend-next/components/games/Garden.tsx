import { useEffect, useState } from "react";
import { mediaUrl } from "@/lib/media";
import type { GameOption, GameView } from "@/lib/types";

// My Garden's own screens: the windowsill scene with its plaque of needs,
// the greenhouse of picked flowers, and the box of seed packets.

/**
 * A looked-after thing's needs (My Garden's water, sunlight, happiness) as
 * rows of dots: filled for each level reached. Read out as "Water: 3 of 5".
 */
export function Meters({ meters }: { meters: NonNullable<GameView["meters"]> }) {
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
export function GardenScene({ view, plant }: { view: GameView; plant: React.ReactNode }) {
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
export function Shelf({ view }: { view: GameView }) {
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

/** My Garden's seed screen: paper seed packets standing in a wooden seed box. */
export function SeedBox({
  view,
  busy,
  onChoose,
}: {
  view: GameView;
  busy: boolean;
  onChoose: (o: GameOption) => void;
}) {
  const choose = onChoose;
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
