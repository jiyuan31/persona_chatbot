"use client";

/**
 * "Did you mean Bethlehem?" after a city that is a near miss of a place the
 * app's local groups serve (backend/community/local.py suggest_city). The
 * city is saved as typed; this only offers the fix. On About you and in
 * onboarding (app/setup), the same words.
 */
export function CitySuggestion({
  typed,
  suggested,
  busy,
  onUse,
  onKeep,
  keepLabel,
}: {
  typed: string;
  suggested: string;
  busy: boolean;
  onUse: () => void;
  onKeep: () => void;
  /** Onboarding goes on after either choice; About you just closes the note. */
  keepLabel?: string;
}) {
  return (
    <div className="notice city-suggestion" role="status">
      <p>
        Did you mean <strong>{suggested}</strong>? “{typed}” doesn’t match a place I know groups for, so you may be
        missing help near you.
      </p>
      <div className="actions">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={onUse}>
          Use “{suggested}”
        </button>
        <button type="button" className="btn" disabled={busy} onClick={onKeep}>
          {keepLabel ?? `Keep “${typed}”`}
        </button>
      </div>
    </div>
  );
}
