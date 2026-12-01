import { describe, expect, it } from "vitest";
import { usedTiles } from "@/components/games/TextAnswer";

const TILES = ["R", "R", "V", "I", "E"];
const sorted = (s: Set<number>) => [...s].sort((a, b) => a - b);

describe("usedTiles (Word Unscramble letter tiles)", () => {
  it("fades the tiles that were tapped", () => {
    expect(sorted(usedTiles(TILES, "RIV", [0, 3, 2]))).toEqual([0, 2, 3]);
  });

  it("fades the tapped one of two matching letters", () => {
    expect(sorted(usedTiles(TILES, "R", [1]))).toEqual([1]);
    expect(sorted(usedTiles(TILES, "RR", [1, 0]))).toEqual([0, 1]);
  });

  it("lets typed letters use tiles too, in any case", () => {
    expect(sorted(usedTiles(TILES, "riv", []))).toEqual([0, 2, 3]);
  });

  it("mixes typed and tapped letters", () => {
    expect(sorted(usedTiles(TILES, "RIVE", [-1, -1, -1, 4]))).toEqual([0, 2, 3, 4]);
  });

  it("ignores letters that are not among the tiles, and extra copies", () => {
    expect(sorted(usedTiles(TILES, "XRRR", []))).toEqual([0, 1]);
  });

  it("frees a tile when its letter is removed or retyped differently", () => {
    expect(sorted(usedTiles(TILES, "RI", [0, 3, 2]))).toEqual([0, 3]);
    expect(sorted(usedTiles(TILES, "E", [0]))).toEqual([4]);
  });
});
