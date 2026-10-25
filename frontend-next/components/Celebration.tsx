"use client";

import type { CSSProperties } from "react";

const COLOURS = ["#f2c14e", "#e65353", "#77a9d0", "#6fb35a", "#f5a6c0"];

// Fixed (not random) positions so every celebration looks the same and calm.
const PIECES = Array.from({ length: 28 }, (_, i) => ({
  x: `${(i * 37 + 5) % 100}%`,
  delay: `${(i % 7) * 0.12}s`,
  drift: `${((i % 5) - 2) * 18}px`,
  colour: COLOURS[i % COLOURS.length],
}));

/**
 * Shown on a finished game's summary when the player made no mistakes.
 * One short confetti burst, no flashing; it stays still for people who ask
 * their device to reduce motion.
 */
export function Celebration() {
  return (
    <div className="celebration" role="status">
      <div className="confetti" aria-hidden="true">
        {PIECES.map((p, i) => (
          <span
            key={i}
            style={
              { "--x": p.x, "--delay": p.delay, "--drift": p.drift, "--colour": p.colour } as CSSProperties
            }
          />
        ))}
      </div>
      <svg className="celebration-trophy" viewBox="0 0 96 96" aria-hidden="true" focusable="false">
        <path d="M30 22H17c0 15 7 22 16 22M66 22h13c0 15-7 22-16 22" fill="none" stroke="#c99a2e" strokeWidth="5" strokeLinecap="round" />
        <path d="M28 12h40v22c0 15-9 26-20 26S28 49 28 34Z" fill="#f2c14e" stroke="#c99a2e" strokeWidth="3" strokeLinejoin="round" />
        <path d="M48 20l3.5 7.2 7.9 1.1-5.7 5.6 1.4 7.8-7.1-3.7-7.1 3.7 1.4-7.8-5.7-5.6 7.9-1.1Z" fill="#fff8e1" />
        <rect x="43" y="58" width="10" height="12" fill="#c99a2e" />
        <rect x="30" y="70" width="36" height="12" rx="3" fill="#7a5230" />
      </svg>
      <p className="celebration-title">Perfect score!</p>
      <p className="celebration-text">No mistakes at all. Wonderful!</p>
    </div>
  );
}
