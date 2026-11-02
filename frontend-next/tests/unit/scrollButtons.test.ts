import { describe, expect, it } from "vitest";
import { canScroll, findScroller, scrollEnds } from "@/components/ScrollButtons";

describe("scroll buttons", () => {
  it("only appear when the page has enough to scroll", () => {
    expect(canScroll({ scrollHeight: 2000, clientHeight: 600 })).toBe(true);
    expect(canScroll({ scrollHeight: 640, clientHeight: 600 })).toBe(false);
    expect(canScroll({ scrollHeight: 600, clientHeight: 600 })).toBe(false);
  });

  it("hide the button going to an end that is already in view", () => {
    const page = { scrollHeight: 2000, clientHeight: 600 };
    expect(scrollEnds({ ...page, scrollTop: 0 })).toEqual({ atTop: true, atBottom: false });
    expect(scrollEnds({ ...page, scrollTop: 30 })).toEqual({ atTop: true, atBottom: false }); // a little slack
    expect(scrollEnds({ ...page, scrollTop: 700 })).toEqual({ atTop: false, atBottom: false });
    expect(scrollEnds({ ...page, scrollTop: 1370 })).toEqual({ atTop: false, atBottom: true });
    expect(scrollEnds({ ...page, scrollTop: 1400 })).toEqual({ atTop: false, atBottom: true });
  });

  it("use the page's scroll area", () => {
    const main = document.createElement("main");
    main.innerHTML = `<header>Title</header><div class="messages memories"><p>Hello</p></div>`;
    expect(findScroller(main)?.className).toBe("messages memories");
    expect(findScroller(document.createElement("main"))).toBeNull();
  });
});
