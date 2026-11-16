import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CATCH_UP_MS, MIN_CHARS_PER_SECOND, nextShown, useSmoothText } from "@/hooks/useSmoothText";

const REPLY =
  "It is good to hear from you. Would you like to tell me a little about your morning, or shall we talk about something else?";

/** Frames of 16 ms until all of ``text`` is shown, starting from ``from``. */
function framesToShow(text: string, from = 0): number {
  let shown = from;
  let frames = 0;
  while (shown < text.length) {
    shown = nextShown(shown, text, 16);
    frames += 1;
  }
  return frames;
}

describe("nextShown (smooth streamed replies)", () => {
  it("never stops part-way through a word", () => {
    let shown = 0;
    while (shown < REPLY.length) {
      shown = nextShown(shown, REPLY, 16);
      expect(shown === REPLY.length || /\s/.test(REPLY[shown])).toBe(true);
    }
  });

  it("shows a little each frame instead of a whole burst at once", () => {
    const first = nextShown(0, REPLY, 16);
    expect(first).toBeGreaterThan(0);
    expect(first).toBeLessThan(REPLY.length / 2);
  });

  it("catches up with a burst within about half a second", () => {
    expect(framesToShow(REPLY) * 16).toBeLessThanOrEqual(CATCH_UP_MS * 2);
  });

  it("keeps a steady pace when only a little is waiting", () => {
    const text = "a b c d e f g h i j k l m n o p";
    const after = nextShown(0, text, 100);
    expect(after).toBeGreaterThanOrEqual(Math.floor((MIN_CHARS_PER_SECOND * 100) / 1000) - 1);
  });

  it("shows everything once caught up, and copes with shorter text", () => {
    expect(nextShown(REPLY.length, REPLY, 16)).toBe(REPLY.length);
    expect(nextShown(50, "Short.", 16)).toBe(6);
  });
});

describe("useSmoothText", () => {
  afterEach(() => vi.useRealTimers());

  it("keeps showing words while pieces arrive faster than it ticks, then catches up", () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] });
    const { result, rerender } = renderHook(({ text }) => useSmoothText(text, true), {
      initialProps: { text: "" },
    });
    // A piece every 10 ms, quicker than the 33 ms tick.
    const words = REPLY.split(" ");
    const lengths: number[] = [];
    for (let i = 1; i <= words.length; i++) {
      rerender({ text: words.slice(0, i).join(" ") });
      act(() => vi.advanceTimersByTime(10));
      lengths.push(result.current.length);
    }
    expect(Math.max(...lengths)).toBeGreaterThan(0); // it did not stall
    expect(lengths.every((n, i) => i === 0 || n >= lengths[i - 1])).toBe(true);
    act(() => vi.advanceTimersByTime(CATCH_UP_MS * 2));
    expect(result.current).toBe(REPLY);
  });

  it("shows the whole text at once when turned off", () => {
    const { result } = renderHook(() => useSmoothText(REPLY, false));
    expect(result.current).toBe(REPLY);
  });
});
