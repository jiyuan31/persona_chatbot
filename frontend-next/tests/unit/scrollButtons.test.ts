import { describe, expect, it } from "vitest";
import { canScroll, findScroller } from "@/components/ScrollButtons";

describe("scroll buttons", () => {
  it("only appear when the page has enough to scroll", () => {
    expect(canScroll({ scrollHeight: 2000, clientHeight: 600 })).toBe(true);
    expect(canScroll({ scrollHeight: 640, clientHeight: 600 })).toBe(false);
    expect(canScroll({ scrollHeight: 600, clientHeight: 600 })).toBe(false);
  });

  it("use the page's scroll area", () => {
    const main = document.createElement("main");
    main.innerHTML = `<header>Title</header><div class="messages memories"><p>Hello</p></div>`;
    expect(findScroller(main)?.className).toBe("messages memories");
    expect(findScroller(document.createElement("main"))).toBeNull();
  });
});
