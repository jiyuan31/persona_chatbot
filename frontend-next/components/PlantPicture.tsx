"use client";

import { useEffect, useRef, useState } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";

/**
 * A game picture that lives (My Garden's plant): pictures drawn over it
 * (packed soil, greenfly, a ladybird), a soft fade when it changes (a new
 * stage of growth), and short effects played over it after a move (a
 * watering can pouring, a gloved hand wiping the leaves, petals as it
 * blooms). Each set of effects plays once: `effectKey` changes when there are
 * new ones, and the last one played is remembered for this game, so opening
 * it again the same day does not play it again. With the device's reduce
 * motion setting on, no fade and no effects: the picture just changes.
 */
export function PlantPicture({
  src,
  backdrop,
  layers,
  alt,
  effects,
  effectKey,
  rememberAs,
  className = "game-image game-image-stack",
}: {
  src: string;
  /** A scene behind the picture (My Garden's windowsill and its sky). */
  backdrop?: string | null;
  layers: string[];
  alt: string;
  effects: string[];
  effectKey: number | null | undefined;
  /** Where the last effect played is remembered (this game's id). */
  rememberAs: string;
  /** Its own frame (a card by default; a plant standing in a scene has none). */
  className?: string;
}) {
  const reduced = useReducedMotion();
  const [previous, setPrevious] = useState<string | null>(null);
  const shown = useRef(src);
  const [playing, setPlaying] = useState<{ key: string; name: string; detail?: string }[]>([]);
  const base = gameFolder(src);

  // A new picture fades in over the one before.
  useEffect(() => {
    if (shown.current === src) return;
    if (!reduced) {
      setPrevious(shown.current);
      const done = window.setTimeout(() => setPrevious(null), 950);
      shown.current = src;
      return () => window.clearTimeout(done);
    }
    shown.current = src;
  }, [src, reduced]);

  // New effects play once, one after another. Keyed by their names, not the
  // list itself: a fresh copy of the same view (the game opened, then read
  // again) would otherwise stop them as they start, already marked as played.
  const effectNames = effects.join("|");
  useEffect(() => {
    const effects = effectNames ? effectNames.split("|") : [];
    if (effectKey == null || effects.length === 0 || reduced) return;
    const storeKey = `game-effect:${rememberAs}`;
    let last = -1;
    try {
      last = Number(window.localStorage.getItem(storeKey) ?? -1);
    } catch {
      // Without storage, every set is new: at worst one plays again.
    }
    if (effectKey <= last) return;
    const timers: number[] = [];
    effects.forEach((effect, n) => {
      const [name, detail] = effect.split(":");
      const key = `${effectKey}-${n}`;
      timers.push(
        window.setTimeout(() => {
          // Marked as played once it starts, not before: if the picture is
          // replaced first (the screen redrawn as the game opens), the new
          // one plays it instead of finding it already marked.
          if (n === 0) {
            try {
              window.localStorage.setItem(storeKey, String(effectKey));
            } catch {
              // As above.
            }
          }
          setPlaying((now) => [...now, { key, name, detail }]);
        }, n * 1900),
        window.setTimeout(() => setPlaying((now) => now.filter((p) => p.key !== key)), n * 1900 + 2900),
      );
    });
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [effectKey, effectNames, reduced, rememberAs]);

  return (
    <span className={className} role="img" aria-label={alt}>
      {/* The scene first, then the plant standing in it. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {backdrop && <img src={backdrop} alt="" />}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {previous && <img src={previous} alt="" />}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img key={src} src={src} alt="" className={previous ? "is-new" : undefined} />
      {layers.map((layer) => (
        // eslint-disable-next-line @next/next/no-img-element
        <img key={layer} src={layer} alt="" />
      ))}
      {playing.map((p) => (
        <Effect key={p.key} name={p.name} detail={p.detail} base={base} />
      ))}
    </span>
  );
}

/**
 * The game's media folder, where the effects' pictures are (actions/,
 * effects/), from the plant's picture: the plant drawn on its own lives one
 * level down, in plain/ (".../my-garden/plain/flower-rose.svg" gives
 * ".../my-garden/").
 */
export function gameFolder(src: string): string {
  const folder = src.slice(0, src.lastIndexOf("/") + 1);
  return folder.endsWith("/plain/") ? folder.slice(0, -"plain/".length) : folder;
}

type Part = { className?: string; style?: Record<string, string>; picture?: string };

/** The pieces of one effect: what each looks like is in layout.css (.fx-*). */
export function effectParts(name: string, detail: string | undefined, base: string): Part[] {
  const at = (x: number, y: number, d: number, className?: string): Part => ({
    className,
    style: { "--x": `${x}%`, "--y": `${y}%`, "--d": `${d}s` },
  });
  switch (name) {
    case "water":
      // The can tips in and pours; drops fall onto the plant meanwhile.
      return [
        { className: "can", picture: `${base}actions/water.svg` },
        ...[[50, 0.75], [44, 0.9], [54, 1.05], [47, 1.2], [52, 1.35], [45, 1.5]].map(([x, d]) => at(x, 0, d, "drop")),
      ];
    case "sun":
      return [{}];
    case "feed":
      return [
        { className: "bag", picture: `${base}effects/food-bag.svg` },
        ...Array.from({ length: 12 }, (_, n) => at(44 + ((n * 7) % 16), 0, 0.8 + n * 0.08, "grain")),
      ];
    case "wipe":
      return [
        { className: "glove", picture: `${base}effects/glove-cloth.svg` },
        ...[[30, 40], [62, 34], [48, 56]].map(([x, y], n) => at(x, y, 1.8 + n * 0.12, "spark")),
      ];
    case "loosen":
      return [
        { className: "fork", picture: `${base}effects/glove-fork.svg` },
        ...[[46, -60, 0.75], [54, 60, 0.85], [50, -40, 1.1], [44, 50, 1.4], [56, -50, 1.5], [48, 70, 1.75]].map(
          ([x, dx, d]) => ({ className: "crumb", style: { "--x": `${x}%`, "--dx": `${dx}%`, "--d": `${d}s` } }),
        ),
      ];
    case "talk":
      return [{}];
    case "grow":
      return [[28, 40], [66, 32], [40, 22], [70, 58], [24, 62], [52, 14]].map(([x, y], n) => at(x, y, n * 0.1));
    case "bloom":
      return [
        ...Array.from({ length: 12 }, (_, n) => ({
          className: "petal",
          style: { "--a": `${n * 30}deg`, "--c": detail ?? "#f2c14e", "--d": `${(n / 12) * 0.2}s` },
        })),
        ...[[22, 18], [74, 16], [80, 46], [16, 46]].map(([x, y], n) => at(x, y, 0.3 + n * 0.1, "spark")),
      ];
    case "friend": {
      // From where the ladybird is: on the rim (walking, resting) or the stem.
      const [x, y] = { walk: [64, 56], rest: [58, 56], climb: [47, 52] }[detail ?? "walk"] ?? [60, 56];
      return [at(x, y, 0)];
    }
    default:
      return [];
  }
}

function Effect({ name, detail, base }: { name: string; detail?: string; base: string }) {
  return (
    <span className={`game-effect fx-${name}`} aria-hidden="true">
      {effectParts(name, detail, base).map((part, n) => (
        <i key={n} className={part.className} style={part.style as React.CSSProperties}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {part.picture && <img src={part.picture} alt="" />}
        </i>
      ))}
    </span>
  );
}
