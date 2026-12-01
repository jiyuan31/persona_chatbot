import { useEffect, useRef, useState } from "react";
import type { GameAction, GameView } from "@/lib/types";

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

/** A typed answer, with Word Unscramble's letter tiles to tap instead of typing. */
export function TextAnswer({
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
