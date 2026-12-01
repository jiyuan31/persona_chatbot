import { describe, expect, it } from "vitest";
import { GREENHOUSE_HOLDS, greenhousePlace } from "@/components/games/Garden";

describe("greenhouse", () => {
  it("holds eight: two shelves of four", () => {
    expect(GREENHOUSE_HOLDS).toBe(8);
  });

  it("fills the top shelf left to right, then the bottom one", () => {
    const places = Array.from({ length: 8 }, (_, n) => greenhousePlace(n));
    const top = places.slice(0, 4);
    const bottom = places.slice(4);
    expect(top.every((p) => p.top === top[0].top)).toBe(true);
    expect(bottom.every((p) => p.top === bottom[0].top)).toBe(true);
    expect(bottom[0].top).toBeGreaterThan(top[0].top);
    expect(top.map((p) => p.left)).toEqual([...top.map((p) => p.left)].sort((a, b) => a - b));
    // Labels sit on the shelf's edge, under the middle of each pot.
    expect(top[0].labelTop).toBeGreaterThan(top[0].top);
    expect(places.every((p) => p.left >= 0 && p.left < 100 && p.top >= 0 && p.labelTop < 100)).toBe(true);
  });
});
