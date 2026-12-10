"use client";

import { useState } from "react";

type Props = {
  /** A unique id for the text box (several rows of History can rename). */
  id: string;
  /** The title as shown, so a word can be fixed rather than all retyped. */
  initial: string;
  onSave: (title: string) => Promise<void>;
  onCancel: () => void;
  className?: string;
};

/**
 * Rename a conversation: a text box filled with its current title (it was
 * empty when the title had been made automatically), Save and Cancel.
 * Escape cancels. Used on History (ConversationListItem) and at the top of a
 * conversation (ChatPanel).
 */
export function RenameForm({ id, initial, onSave, onCancel, className = "rename-form" }: Props) {
  const [draft, setDraft] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft.trim()) {
      setError("Please enter a title.");
      return;
    }
    setSaving(true);
    try {
      await onSave(draft.trim());
    } catch {
      setError("We could not rename this conversation. Please try again.");
      setSaving(false);
    }
  };

  return (
    <form className={className} onSubmit={save}>
      <label htmlFor={id}>New title</label>
      <input
        id={id}
        value={draft}
        maxLength={200}
        autoFocus
        onFocus={(e) => e.currentTarget.select()}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => e.key === "Escape" && onCancel()}
      />
      {error && <span role="alert">{error}</span>}
      <div className="actions">
        <button type="submit" className="btn btn-primary" disabled={saving}>
          {saving ? "Saving…" : "Save"}
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
