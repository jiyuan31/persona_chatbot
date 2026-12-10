import { describe, expect, it } from "vitest";
import { albumColumns, placeTiles, TILE_GAP, tileRatio } from "@/lib/albumTiles";

describe("tileRatio", () => {
  it("keeps an ordinary photo's shape", () => {
    expect(tileRatio(1600, 1200)).toBeCloseTo(4 / 3);
    expect(tileRatio(1200, 1500)).toBeCloseTo(0.8);
  });

  it("limits very tall and very wide photos", () => {
    expect(tileRatio(500, 2000)).toBeCloseTo(2 / 3);
    expect(tileRatio(3000, 1000)).toBe(2);
  });

  it("shows a photo without a known size as a square", () => {
    expect(tileRatio(null, null)).toBe(1);
    expect(tileRatio(0, 800)).toBe(1);
  });
});

describe("albumColumns", () => {
  it("fits columns at least 11em wide", () => {
    expect(albumColumns(846)).toBe(3);
    expect(albumColumns(1200)).toBe(5);
  });

  it("gives a narrow screen two columns, and one only when very narrow", () => {
    expect(albumColumns(312)).toBe(2);
    expect(albumColumns(250)).toBe(1);
  });

  it("gives fewer columns with larger text", () => {
    expect(albumColumns(846, 28)).toBe(2);
  });
});

describe("placeTiles", () => {
  it("puts the first tiles across the top, then each in the shortest column", () => {
    const { places, height } = placeTiles([300, 150, 200, 100], 3);
    expect(places).toEqual([
      { column: 0, top: 0 },
      { column: 1, top: 0 },
      { column: 2, top: 0 },
      { column: 1, top: 150 + TILE_GAP },
    ]);
    expect(height).toBe(300);
  });

  it("stacks tiles in one column", () => {
    const { places, height } = placeTiles([100, 100], 1);
    expect(places.map((p) => p.top)).toEqual([0, 100 + TILE_GAP]);
    expect(height).toBe(200 + TILE_GAP);
  });
});
