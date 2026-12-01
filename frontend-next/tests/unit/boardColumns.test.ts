import { describe, expect, it } from "vitest";
import { boardColumns } from "@/components/games/Board";

describe("boardColumns", () => {
  it("lays the levels' boards out in two full rows", () => {
    expect(boardColumns(4)).toBe(2); // Easy
    expect(boardColumns(6)).toBe(3); // Medium
    expect(boardColumns(10)).toBe(5); // Hard
  });

  it("keeps rows full and at most five across for bigger boards", () => {
    expect(boardColumns(12)).toBe(4);
    expect(boardColumns(24)).toBe(4);
    expect(boardColumns(15)).toBe(5);
    expect(boardColumns(7)).toBe(4);
  });
});
