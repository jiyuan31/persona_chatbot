"use client";

import { useEffect, useState } from "react";

/** Below this much hidden content the page is short enough to need no buttons. */
const MIN_OVERFLOW_PX = 80;

type Placement = { bottom: number; right: number; bottomLabel: string };

/** The page's scroll area: every page in the chat shell scrolls in `.messages`. */
export function findScroller(root: ParentNode): HTMLElement | null {
  return root.querySelector<HTMLElement>(".messages");
}

/** Whether the area holds enough hidden content to be worth the buttons. */
export function canScroll(el: Pick<HTMLElement, "scrollHeight" | "clientHeight">): boolean {
  return el.scrollHeight - el.clientHeight > MIN_OVERFLOW_PX;
}

function scrollBehavior(): ScrollBehavior {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
}

const samePlacement = (a: Placement, b: Placement) =>
  a.bottom === b.bottom && a.right === b.right && a.bottomLabel === b.bottomLabel;

/**
 * Round ↑ / ↓ buttons over the current page's scroll area, shown while the
 * page is long enough to scroll. They are arrows only; the label shows on
 * hover and is read by screen readers. A scroll area can rename the bottom
 * one with `data-bottom-label` (e.g. "Go to latest message").
 */
export function ScrollButtons({ container }: { container: React.RefObject<HTMLElement | null> }) {
  const [placement, setPlacement] = useState<Placement | null>(null);

  useEffect(() => {
    const root = container.current;
    if (!root) return;
    let frame = 0;
    const update = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const el = findScroller(root);
        // The marked area keeps room at its end for the buttons (styles/layout.css).
        // Once marked it stays scrollable, so marking never toggles itself off.
        if (!el || !canScroll(el)) {
          el?.removeAttribute("data-scroll-buttons");
          setPlacement(null);
          return;
        }
        el.setAttribute("data-scroll-buttons", "");
        const outer = root.getBoundingClientRect();
        const inner = el.getBoundingClientRect();
        const next: Placement = {
          bottom: Math.round(outer.bottom - inner.bottom) + 12,
          right: Math.round(outer.right - inner.right) + 20,
          bottomLabel: el.dataset.bottomLabel ?? "Go to bottom of the page",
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
    return () => {
      cancelAnimationFrame(frame);
      mutations.disconnect();
      sizes.disconnect();
      window.removeEventListener("resize", update);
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
      <button
        type="button"
        className="btn round-button"
        onClick={() => go("top")}
        aria-label="Go to top of the page"
        title="Go to top of the page"
      >
        <span aria-hidden="true">↑</span>
      </button>
      <button
        type="button"
        className="btn round-button"
        onClick={() => go("bottom")}
        aria-label={placement.bottomLabel}
        title={placement.bottomLabel}
      >
        <span aria-hidden="true">↓</span>
      </button>
    </div>
  );
}
