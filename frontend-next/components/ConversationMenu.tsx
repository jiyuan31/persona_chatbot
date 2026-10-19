"use client";

import { useEffect, useRef, useState } from "react";

type Props = {
  title: string;
  onRename: () => void;
  onArchive: () => void;
  onDelete: () => void;
};

/** "Options for {title}" button with Rename / Archive / Delete. Escape closes it. */
export function ConversationMenu({ title, onRename, onArchive, onDelete }: Props) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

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
        <span aria-hidden="true">⋯</span>
      </button>
      {open && (
        <div className="menu" role="menu">
          <button role="menuitem" onClick={choose(onRename)} autoFocus>
            Rename
          </button>
          <button role="menuitem" onClick={choose(onArchive)}>
            Archive
          </button>
          <button role="menuitem" onClick={choose(onDelete)}>
            Delete
          </button>
        </div>
      )}
    </div>
  );
}
