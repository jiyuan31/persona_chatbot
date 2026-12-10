"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { MenuIcon } from "./MenuIcons";

/** The visible area the menu must fit in: the nearest scrolling ancestor, or the window. */
function visibleArea(el: HTMLElement): { top: number; bottom: number } {
  for (let node = el.parentElement; node; node = node.parentElement) {
    const { overflowY } = getComputedStyle(node);
    if (overflowY === "auto" || overflowY === "scroll" || overflowY === "hidden") {
      const r = node.getBoundingClientRect();
      return { top: Math.max(r.top, 0), bottom: Math.min(r.bottom, window.innerHeight) };
    }
  }
  return { top: 0, bottom: window.innerHeight };
}

type Props = {
  title: string;
  onRename: () => void;
  /** Left out where deleting is done another way (a private session's End session). */
  onDelete?: () => void;
};

/**
 * ⋯ ("Options for {title}" to screen readers) with Rename / Delete. Escape
 * closes it. On History, and beside a conversation's name.
 */
export function ConversationMenu({ title, onRename, onDelete }: Props) {
  const [open, setOpen] = useState(false);
  // Near the bottom of the list the menu opens upward, so all of it shows
  // without scrolling.
  const [upward, setUpward] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!open || !menu.current || !button.current) return;
    const area = visibleArea(wrap.current ?? button.current);
    const b = button.current.getBoundingClientRect();
    const height = menu.current.offsetHeight;
    const roomBelow = area.bottom - b.bottom;
    const roomAbove = b.top - area.top;
    setUpward(roomBelow < height + 8 && roomAbove > roomBelow);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    const onClick = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [open]);

  const choose = (fn: () => void) => () => {
    setOpen(false);
    fn();
  };

  return (
    <div className="menu-wrap" ref={wrap}>
      <button
        ref={button}
        type="button"
        className="btn menu-button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Options for ${title}`}
        onClick={() => setOpen((v) => !v)}
      >
        <MenuIcon name="more" />
      </button>
      {open && (
        <div ref={menu} className={upward ? "menu menu-up" : "menu"} role="menu">
          <button role="menuitem" onClick={choose(onRename)} autoFocus>
            Rename
          </button>
          {onDelete && (
            <button role="menuitem" onClick={choose(onDelete)}>
              Delete
            </button>
          )}
        </div>
      )}
    </div>
  );
}
