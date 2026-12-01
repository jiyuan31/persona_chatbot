import { describe, expect, it } from "vitest";
import { answersInRow } from "@/components/games/GameInput";
import type { GameOption } from "@/lib/types";

const option = (label: string, extra: Partial<GameOption> = {}): GameOption => ({
  id: label,
  label,
  description: null,
  image_url: null,
  ...extra,
});
const answers = (...labels: string[]) => labels.map((label) => option(label));

describe("answersInRow (short answers side by side on a wide screen)", () => {
  it("puts two to four short answers in a row", () => {
    expect(answersInRow(answers("$6", "$5", "$7"))).toBe(true);
    expect(answersInRow(answers("10:15", "10:30"))).toBe(true);
    expect(answersInRow(answers("Monday", "Tuesday", "Friday", "Sunday"))).toBe(true);
    expect(answersInRow(answers("30 minutes", "1 hour", "2 hours"))).toBe(true);
  });

  it("keeps longer answers one a line", () => {
    expect(answersInRow(answers("1 hour 15 minutes", "1 hour 25 minutes", "1 hour 35 minutes"))).toBe(false);
    expect(answersInRow(answers("The Pacific Ocean", "The Atlantic", "The Arctic"))).toBe(false);
  });

  it("leaves pictures, descriptions, a lone choice and long lists alone", () => {
    expect(answersInRow([option("Cat", { image_url: "/cat.svg" }), option("Dog")])).toBe(false);
    expect(answersInRow([option("Easy", { description: "Two groups" }), option("Hard")])).toBe(false);
    expect(answersInRow(answers("Next picture"))).toBe(false);
    expect(answersInRow(answers("1", "2", "3", "4", "5"))).toBe(false);
  });
});
