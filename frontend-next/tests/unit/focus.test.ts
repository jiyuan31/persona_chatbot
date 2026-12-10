// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { focusSoon, headingNear } from "@/lib/focus";

const nextFrame = () => new Promise((r) => requestAnimationFrame(() => r(null)));

afterEach(() => {
  document.body.innerHTML = "";
});

describe("headingNear", () => {
  it("finds the heading of the box a button is in", () => {
    document.body.innerHTML =
      '<section><h3 id="t">Your reminders</h3><ul><li><button id="b">Yes, delete</button></li></ul></section>';
    expect(headingNear(document.getElementById("b"))?.id).toBe("t");
  });

  it("finds nothing outside a box", () => {
    document.body.innerHTML = '<button id="b">Delete</button>';
    expect(headingNear(document.getElementById("b"))).toBeNull();
  });
});

describe("focusSoon", () => {
  it("focuses a heading, making it focusable from script only", async () => {
    document.body.innerHTML = '<h3 id="t">Your reminders</h3>';
    focusSoon(document.getElementById("t"));
    await nextFrame();
    expect(document.activeElement?.id).toBe("t");
    expect(document.getElementById("t")?.getAttribute("tabindex")).toBe("-1");
  });

  it("skips a target that has left the page", async () => {
    document.body.innerHTML = '<h2 id="a">Today</h2><h2 id="b">Yesterday</h2>';
    const gone = document.getElementById("a")!;
    gone.remove();
    focusSoon(gone, document.getElementById("b"));
    await nextFrame();
    expect(document.activeElement?.id).toBe("b");
  });

  it("leaves a button's own tab order alone", async () => {
    document.body.innerHTML = '<button id="b">Add a photo</button>';
    focusSoon(document.getElementById("b"));
    await nextFrame();
    expect(document.activeElement?.id).toBe("b");
    expect(document.getElementById("b")?.hasAttribute("tabindex")).toBe(false);
  });
});
