"use client";

import { useEffect, useRef, useState } from "react";

/**
 * A streamed reply arrives in uneven bursts (a few words, a pause, half a
 * sentence), which made the bubble lurch while people began to read it.
 * useSmoothText shows the text received so far word by word at a steady
 * pace instead. It never slows a reply down: the pace rises with the backlog,
 * so the words shown stay within about a quarter of a second of the words
 * received, and the saved reply replaces the bubble the moment it arrives.
 */

/** The slowest pace, in characters a second (about 12 words). */
export const MIN_CHARS_PER_SECOND = 60;
/** How quickly a backlog is shown: most of it within this many milliseconds. */
export const CATCH_UP_MS = 250;
/** How often more words are shown (about 30 times a second). */
const TICK_MS = 33;

/**
 * How many characters of ``target`` to show after ``elapsedMs`` more, given
 * ``shown`` now: at least the slowest pace, more when far behind, and always
 * up to the end of a word, so no word is shown half written.
 */
export function nextShown(shown: number, target: string, elapsedMs: number): number {
  const backlog = target.length - shown;
  if (backlog <= 0) return target.length;
  const steady = (MIN_CHARS_PER_SECOND * elapsedMs) / 1000;
  const catchUp = backlog * (1 - Math.exp(-elapsedMs / CATCH_UP_MS));
  let next = Math.min(target.length, shown + Math.max(1, Math.ceil(Math.max(steady, catchUp))));
  // On to the end of the word being written.
  while (next < target.length && !/\s/.test(target[next])) next += 1;
  return next;
}

/** ``target`` shown word by word; all of it at once when ``enabled`` is false. */
export function useSmoothText(target: string, enabled: boolean): string {
  const [shown, setShown] = useState(0);
  const shownRef = useRef(0);
  const targetRef = useRef(target);
  targetRef.current = target;
  // One timer runs while there is text to catch up on. It is not restarted
  // for each new piece: pieces can come faster than it ticks.
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    // No reply being written: the next one starts from nothing.
    if (!target) {
      shownRef.current = 0;
      setShown(0);
      return;
    }
    if (!enabled || timer.current !== null || shownRef.current >= target.length) return;
    // A short timer, not animation frames: frames stop in a window that is
    // not being drawn, and the text should still keep up there.
    let last = performance.now();
    const tick = () => {
      const now = performance.now();
      const text = targetRef.current;
      const next = nextShown(shownRef.current, text, now - last);
      last = now;
      shownRef.current = next;
      setShown(next);
      timer.current = next < text.length ? setTimeout(tick, TICK_MS) : null;
    };
    timer.current = setTimeout(tick, TICK_MS);
  }, [target, enabled]);

  useEffect(
    () => () => {
      if (timer.current !== null) clearTimeout(timer.current);
      timer.current = null;
    },
    [],
  );

  return enabled ? target.slice(0, shown) : target;
}
