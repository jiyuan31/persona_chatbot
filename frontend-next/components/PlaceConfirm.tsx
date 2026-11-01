"use client";

import { useEffect, useRef } from "react";
import { ApiError } from "@/lib/api";

/** The backend's "your country and city disagree" message, or null for any other error. */
export function placeMismatchMessage(err: unknown): string | null {
  if (!(err instanceof ApiError) || err.status !== 409 || err.code !== "PLACE_MISMATCH") return null;
  return err.message || "Your country and city seem to disagree.";
}

type Props = {
  /** The mismatch to confirm; null keeps the dialog closed. */
  message: string | null;
  busy: boolean;
  onKeep: () => void;
  onFix: () => void;
};

/**
 * Asks before saving a country and a city that seem to be in different
 * countries: the country decides the emergency numbers safety replies give.
 */
export function PlaceConfirm({ message, busy, onKeep, onFix }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    // Not when already open: older Chrome throws on a second showModal().
    if (message && !dialog.current?.open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [message]);

  return (
    <dialog
      ref={dialog}
      aria-labelledby="place-confirm-title"
      aria-describedby="place-confirm-text"
      // Escape means "Let me fix it"; nothing is saved.
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onFix();
      }}
    >
      <h2 id="place-confirm-title">Is your country right?</h2>
      <p id="place-confirm-text">{message}</p>
      <div className="actions">
        <button type="button" className="btn btn-primary" onClick={onFix} autoFocus disabled={busy}>
          Let me fix it
        </button>
        <button type="button" className="btn" onClick={onKeep} disabled={busy}>
          {busy ? "Saving…" : "Keep my answers"}
        </button>
      </div>
    </dialog>
  );
}

/** After "Let me fix it": put the cursor in the country question. */
export function focusCountryQuestion() {
  const target =
    document.querySelector<HTMLElement>("#profile-country_other") ??
    document.querySelector<HTMLElement>('input[name="country"]:checked') ??
    document.querySelector<HTMLElement>("#profile-location");
  target?.focus();
}
