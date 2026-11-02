import { describe, expect, it } from "vitest";
import { hasUnsavedChanges, leavingHref } from "@/lib/unsaved";

describe("hasUnsavedChanges", () => {
  it("is false for the same answers", () => {
    expect(hasUnsavedChanges({ font_size: "large", high_contrast: true }, { high_contrast: true, font_size: "large" })).toBe(
      false,
    );
  });

  it("notices a changed answer", () => {
    expect(hasUnsavedChanges({ font_size: "extra_large" }, { font_size: "large" })).toBe(true);
    expect(hasUnsavedChanges({ high_contrast: false }, { high_contrast: true })).toBe(true);
  });

  it("ignores the order of a multiple choice", () => {
    expect(hasUnsavedChanges({ interests: ["music", "garden"] }, { interests: ["garden", "music"] })).toBe(false);
    expect(hasUnsavedChanges({ interests: ["music"] }, { interests: ["garden", "music"] })).toBe(true);
  });

  it("treats a missing answer like an empty one", () => {
    expect(hasUnsavedChanges({ location: "" }, {})).toBe(false);
    expect(hasUnsavedChanges({ location: null }, { location: undefined })).toBe(false);
    expect(hasUnsavedChanges({ location: "Leeds" }, {})).toBe(true);
  });
});

describe("leavingHref", () => {
  const here = new URL("http://localhost:3000/chat/settings") as unknown as Location;
  const click = { button: 0, defaultPrevented: false, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false };
  const link = (href: string, attrs: Record<string, string> = {}) => {
    const a = document.createElement("a");
    a.href = href;
    for (const [k, v] of Object.entries(attrs)) a.setAttribute(k, v);
    return a;
  };

  it("returns the page an in-app link opens", () => {
    expect(leavingHref(click, link("/chat/memories"), here)).toBe("/chat/memories");
    expect(leavingHref(click, link("/chat/abc?x=1"), here)).toBe("/chat/abc?x=1");
  });

  it("leaves other clicks alone", () => {
    expect(leavingHref(click, link("/chat/settings"), here)).toBeNull();
    expect(leavingHref(click, link("https://www.cdc.gov/sleep"), here)).toBeNull();
    expect(leavingHref(click, link("/chat/memories", { target: "_blank" }), here)).toBeNull();
    expect(leavingHref(click, link("/chat/memories", { download: "" }), here)).toBeNull();
    expect(leavingHref({ ...click, ctrlKey: true }, link("/chat/memories"), here)).toBeNull();
    expect(leavingHref({ ...click, button: 1 }, link("/chat/memories"), here)).toBeNull();
    expect(leavingHref({ ...click, defaultPrevented: true }, link("/chat/memories"), here)).toBeNull();
  });
});
