import { act, cleanup, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { APP_LOADING_DELAY_MS, AppLoading } from "@/components/AppLoading";

describe("AppLoading", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("shows nothing at first, so a fast start has no flash", () => {
    render(createElement(AppLoading));
    expect(screen.getByRole("status").textContent).toBe("");
  });

  it("shows the card, with its words in the status region, after a moment", () => {
    render(createElement(AppLoading));
    act(() => {
      vi.advanceTimersByTime(APP_LOADING_DELAY_MS);
    });
    expect(screen.getByRole("status").textContent).toContain("Getting things ready…");
  });
});
