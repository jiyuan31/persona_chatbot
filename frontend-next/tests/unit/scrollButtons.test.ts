import { describe, expect, it } from "vitest";
import { canScroll, clearsButtons, findScroller, scrollEnds } from "@/components/ScrollButtons";

describe("room kept for the scroll buttons", () => {
  // The page's content ends at 1000; the buttons cover the last 68px from x = 1300.
  const end = 1000;
  const band = 68;
  const left = 1300;

  it("is not needed when the last row ends left of the buttons", () => {
    const replyButtons = [800, 1000, 1200].map((right) => ({ right, bottom: 1000 }));
    expect(clearsButtons(replyButtons, end, band, left)).toBe(true);
  });

  it("is kept when something in the last row reaches the buttons", () => {
    const userBubble = { right: 1450, bottom: 1000 };
    expect(clearsButtons([{ right: 600, bottom: 1000 }, userBubble], end, band, left)).toBe(false);
    // Just short of the buttons still counts as reaching them.
    expect(clearsButtons([{ right: 1295, bottom: 1000 }], end, band, left)).toBe(false);
  });

  it("ignores wide things higher up the page", () => {
    expect(clearsButtons([{ right: 1500, bottom: 900 }, { right: 700, bottom: 1000 }], end, band, left)).toBe(true);
  });
});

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
