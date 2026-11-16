"use client";

import { useEffect, useRef, useState } from "react";

/** Below this much hidden content the page is short enough to need no buttons. */
const MIN_OVERFLOW_PX = 80;
/** This close to an end counts as there, so a button does not flicker while a reply streams in. */
const END_SLACK_PX = 40;
/** The two buttons side by side (44px each, 8px apart) and their gap from the area's right edge. */
const BUTTONS_WIDTH_PX = 96;
const BUTTONS_RIGHT_PX = 20;
/** The room kept under the page for the buttons (layout.css), less the usual padding. */
const ROOM_PX = 48;

type Box = { right: number; bottom: number };

/**
 * Whether the last row of the page stays clear of the buttons when scrolled
 * to the end: nothing within ``band`` of ``contentEnd`` reaches past
 * ``buttonsLeft``. Then no room need be kept under the page for them (the
 * reply buttons left an empty band under them on a wide screen).
 */
export function clearsButtons(boxes: Box[], contentEnd: number, band: number, buttonsLeft: number): boolean {
  return boxes.every((b) => b.bottom <= contentEnd - band || b.right < buttonsLeft - 8);
}

/** The boxes at the end of the area, in its scrolled coordinates: rows of buttons by their buttons. */
function lastBoxes(el: HTMLElement, band: number): { boxes: Box[]; contentEnd: number } {
  const area = el.getBoundingClientRect();
  const toArea = (r: DOMRect) => ({ right: r.right, bottom: r.bottom - area.top + el.scrollTop });
  const contentEnd = el.scrollHeight - parseFloat(getComputedStyle(el).paddingBottom || "0");
  const boxes: Box[] = [];
  for (let child = el.lastElementChild; child; child = child.previousElementSibling) {
    const rect = child.getBoundingClientRect();
    if (rect.height === 0) continue;
    const box = toArea(rect);
    if (box.bottom <= contentEnd - band) break;
    // A row of buttons spans the width; the buttons in it may not.
    const display = getComputedStyle(child).display;
    const parts = /flex|grid/.test(display) ? Array.from(child.children) : [];
    if (parts.length) {
      for (const part of parts) {
        const r = part.getBoundingClientRect();
        if (r.height > 0) boxes.push(toArea(r));
      }
    } else {
      boxes.push(box);
    }
  }
  return { boxes, contentEnd };
}

type Placement = { bottom: number; right: number; bottomLabel: string; atTop: boolean; atBottom: boolean };

/** The page's scroll area: every page in the chat shell scrolls in `.messages`. */
export function findScroller(root: ParentNode): HTMLElement | null {
  return root.querySelector<HTMLElement>(".messages");
}

/** Whether the area holds enough hidden content to be worth the buttons. */
export function canScroll(el: Pick<HTMLElement, "scrollHeight" | "clientHeight">): boolean {
  return el.scrollHeight - el.clientHeight > MIN_OVERFLOW_PX;
}

/** Which ends of the area are in view: there, the button going to that end is hidden. */
export function scrollEnds(el: Pick<HTMLElement, "scrollTop" | "scrollHeight" | "clientHeight">) {
  return {
    atTop: el.scrollTop <= END_SLACK_PX,
    atBottom: el.scrollHeight - el.scrollTop - el.clientHeight <= END_SLACK_PX,
  };
}

function scrollBehavior(): ScrollBehavior {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
}

const samePlacement = (a: Placement, b: Placement) =>
  a.bottom === b.bottom &&
  a.right === b.right &&
  a.bottomLabel === b.bottomLabel &&
  a.atTop === b.atTop &&
  a.atBottom === b.atBottom;

/** A wide head on a short line: the font's ↑ / ↓ were mostly line, with a
    small head that was hard to see. Drawn in the text colour. */
function ScrollArrow({ direction }: { direction: "up" | "down" }) {
  return (
    <svg className="scroll-arrow" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path
        d={direction === "up" ? "M12 18V6M5 12l7-7 7 7" : "M12 6v12M5 12l7 7 7-7"}
        fill="none"
        stroke="currentColor"
        strokeWidth={2.5}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/**
 * Round ↑ / ↓ buttons over the current page's scroll area, shown while the
 * page is long enough to scroll. They are arrows only; the label shows on
 * hover and is read by screen readers. A scroll area can rename the bottom
 * one with `data-bottom-label` (e.g. "Go to latest message"). At an end, the
 * button going there is hidden.
 */
export function ScrollButtons({ container }: { container: React.RefObject<HTMLElement | null> }) {
  const [placement, setPlacement] = useState<Placement | null>(null);
  const up = useRef<HTMLButtonElement>(null);
  const down = useRef<HTMLButtonElement>(null);

  // A button that just hid loses keyboard focus: hand it to the other one,
  // which always shows (canScroll keeps both ends from being in view at once).
  const atTop = placement?.atTop ?? false;
  const atBottom = placement?.atBottom ?? false;
  useEffect(() => {
    if (atTop && document.activeElement === up.current) down.current?.focus();
    if (atBottom && document.activeElement === down.current) up.current?.focus();
  }, [atTop, atBottom]);

  useEffect(() => {
    const root = container.current;
    if (!root) return;
    let frame = 0;
    const update = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const el = findScroller(root);
        // The marked area keeps room at its end for the buttons (styles/layout.css),
        // unless its last row stays clear of them ("clear"). Once marked it stays
        // scrollable, so marking never toggles itself off: with the room left out
        // it counts as if the room were there.
        const marked = el?.getAttribute("data-scroll-buttons");
        if (!el || !(canScroll(el) || (marked === "clear" && el.scrollHeight + ROOM_PX - el.clientHeight > MIN_OVERFLOW_PX))) {
          el?.removeAttribute("data-scroll-buttons");
          setPlacement(null);
          return;
        }
        const outer = root.getBoundingClientRect();
        const inner = el.getBoundingClientRect();
        const band = parseFloat(getComputedStyle(root).getPropertyValue("--scroll-button-size") || "44") + 24;
        const { boxes, contentEnd } = lastBoxes(el, band);
        // An unsaved-changes bar sits over the end of the page: keep the room.
        const clear =
          !el.querySelector(".save-bar") &&
          clearsButtons(boxes, contentEnd, band, inner.right - BUTTONS_RIGHT_PX - BUTTONS_WIDTH_PX);
        const want = clear ? "clear" : "";
        if (marked !== want) {
          // More room at the end would leave the end of the page under the
          // buttons: if the page was at its end, keep it there.
          const atEnd = el.scrollHeight - el.scrollTop - el.clientHeight < 2;
          el.setAttribute("data-scroll-buttons", want);
          if (atEnd) el.scrollTop = el.scrollHeight;
        }
        const next: Placement = {
          bottom: Math.round(outer.bottom - inner.bottom) + 12,
          right: Math.round(outer.right - inner.right) + 20,
          bottomLabel: el.dataset.bottomLabel ?? "Go to bottom of the page",
          ...scrollEnds(el),
        };
        // Our own render is a mutation too: only update on a real change.
        setPlacement((p) => (p && samePlacement(p, next) ? p : next));
      });
    };
    update();
    // Content arrives, streams in and changes page without a scroll event.
    const mutations = new MutationObserver(update);
    mutations.observe(root, { childList: true, subtree: true, characterData: true });
    const sizes = new ResizeObserver(update);
    sizes.observe(root);
    window.addEventListener("resize", update);
    // Scroll events do not bubble: listen in the capture phase for the page's scroll area.
    root.addEventListener("scroll", update, true);
    return () => {
      cancelAnimationFrame(frame);
      mutations.disconnect();
      sizes.disconnect();
      window.removeEventListener("resize", update);
      root.removeEventListener("scroll", update, true);
    };
  }, [container]);

  if (!placement) return null;
  const go = (where: "top" | "bottom") => {
    const el = container.current && findScroller(container.current);
    if (!el) return;
    el.scrollTo({ top: where === "top" ? 0 : el.scrollHeight, behavior: scrollBehavior() });
  };
  return (
    <div className="scroll-buttons" style={{ bottom: placement.bottom, right: placement.right }}>
      {/* Hidden, not removed: the other button keeps its place under a finger. */}
      <button
        ref={up}
        type="button"
        className="btn round-button"
        style={placement.atTop ? { visibility: "hidden" } : undefined}
        onClick={() => go("top")}
        aria-label="Go to top of the page"
        title="Go to top of the page"
      >
        <ScrollArrow direction="up" />
      </button>
      <button
        ref={down}
        type="button"
        className="btn round-button"
        style={placement.atBottom ? { visibility: "hidden" } : undefined}
        onClick={() => go("bottom")}
        aria-label={placement.bottomLabel}
        title={placement.bottomLabel}
      >
        <ScrollArrow direction="down" />
      </button>
    </div>
  );
}
