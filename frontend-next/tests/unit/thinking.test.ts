import { act, cleanup, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ThinkingBubble, thinkingText } from "@/components/ThinkingBubble";

describe("thinkingText", () => {
  it("starts with Thinking and changes twice, never showing seconds", () => {
    expect(thinkingText(0)).toBe("Thinking…");
    expect(thinkingText(9)).toBe("Thinking…");
    expect(thinkingText(10)).toMatch(/^Still thinking/);
    expect(thinkingText(39)).toMatch(/^Still thinking/);
    expect(thinkingText(40)).toMatch(/^This is taking longer than usual/);
    expect(thinkingText(300)).toMatch(/^This is taking longer than usual/);
    for (const s of [0, 5, 12, 45]) expect(thinkingText(s)).not.toMatch(/\d/);
  });
});

describe("ThinkingBubble", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("names the assistant and updates the status only when the words change", () => {
    render(createElement(ThinkingBubble, { assistantName: "Mia" }));
    expect(screen.getByText("Mia")).toBeTruthy();
    const status = screen.getByRole("status");
    expect(status.textContent).toBe("Thinking…");
    act(() => vi.advanceTimersByTime(9_000));
    expect(status.textContent).toBe("Thinking…");
    act(() => vi.advanceTimersByTime(1_000));
    expect(status.textContent).toMatch(/^Still thinking/);
    act(() => vi.advanceTimersByTime(30_000));
    expect(status.textContent).toMatch(/^This is taking longer than usual/);
  });
});
