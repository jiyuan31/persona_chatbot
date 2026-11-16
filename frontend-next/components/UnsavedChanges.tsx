"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { leavingHref } from "@/lib/unsaved";

type Props = {
  /** The answers differ from the saved ones. */
  dirty: boolean;
  saving: boolean;
  saveLabel: string;
  /** The bar's sentence, when the page has a more useful one than "You have unsaved changes." */
  note?: string;
  /** Saves the form; false when it stopped (an error, or a question to answer first). */
  onSave: () => Promise<boolean>;
  /** Puts the answers back to the saved ones. */
  onUndo: () => void;
};

/**
 * The Save button of a settings form, which turns into a bar stuck to the
 * bottom of the page while there are unsaved changes: the button sat below
 * a long form, and a click on the sidebar (always on screen) lost every
 * change without a word. Leaving with changes asks first: the browser's own
 * prompt for closing the tab, this dialog for a link inside the app.
 * Renders inside the form, so the Save button submits it.
 */
export function UnsavedChanges({ dirty, saving, saveLabel, note = "You have unsaved changes.", onSave, onUndo }: Props) {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const saveButton = useRef<HTMLButtonElement>(null);
  const [leavingTo, setLeavingTo] = useState<string | null>(null);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = ""; // older browsers
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  // Capture phase, so this runs before Next's <Link> handler and can stop it.
  useEffect(() => {
    if (!dirty) return;
    const onClick = (e: MouseEvent) => {
      const anchor = (e.target as Element | null)?.closest?.("a[href]");
      if (!(anchor instanceof HTMLAnchorElement)) return;
      const href = leavingHref(e, anchor, window.location);
      if (!href) return;
      e.preventDefault();
      e.stopPropagation();
      setLeavingTo(href);
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, [dirty]);

  useEffect(() => {
    // Not when already open: older Chrome throws on a second showModal().
    if (leavingTo && !dialog.current?.open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [leavingTo]);

  const saveAndLeave = async () => {
    const to = leavingTo;
    setLeavingTo(null); // closed first: the save may open its own question
    if (to && (await onSave())) router.push(to);
  };

  const leaveWithoutSaving = () => {
    const to = leavingTo;
    setLeavingTo(null);
    if (to) router.push(to);
  };

  const undo = () => {
    onUndo();
    saveButton.current?.focus(); // the Undo button is about to disappear
  };

  return (
    <>
      <div className={dirty ? "save-bar unsaved" : "save-bar"}>
        {dirty && <p className="save-bar-note">{note}</p>}
        {/* The two buttons move together: beside the sentence, or both on the row below. */}
        <div className="save-bar-actions">
          <button ref={saveButton} type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? "Saving…" : saveLabel}
          </button>
          {dirty && (
            <button type="button" className="btn" onClick={undo} disabled={saving}>
              Undo changes
            </button>
          )}
        </div>
      </div>

      <dialog
        ref={dialog}
        aria-labelledby="unsaved-title"
        aria-describedby="unsaved-text"
        // Escape means "Stay here"; nothing is lost.
        onCancel={(e) => {
          e.preventDefault();
          setLeavingTo(null);
        }}
      >
        <h2 id="unsaved-title">Save your changes before leaving?</h2>
        <p id="unsaved-text">If you leave without saving, the changes on this page are lost.</p>
        <div className="actions">
          <button type="button" className="btn" onClick={() => setLeavingTo(null)} autoFocus>
            Stay here
          </button>
          <button type="button" className="btn" onClick={leaveWithoutSaving}>
            Leave without saving
          </button>
          <button type="button" className="btn btn-primary" onClick={saveAndLeave}>
            Save and leave
          </button>
        </div>
      </dialog>
    </>
  );
}
