"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { memoryOfferQuestion } from "@/lib/memories";
import { keys } from "@/lib/queryKeys";
import type { MemoryCandidate } from "@/lib/types";
import { AccountHint } from "./AccountHint";
import { MenuIcon } from "./MenuIcons";

/**
 * "Would you like me to remember this?" cards for candidates returned by
 * /chat. Nothing is saved until the user confirms (the backend keeps them pending).
 * Also what was saved because the user asked for it, with an Undo.
 */
export function MemoryOffers({ conversationId }: { conversationId: string }) {
  const qc = useQueryClient();
  const key = keys.memoryOffers(conversationId);
  const offers = useQuery({
    queryKey: key,
    // Written by useSendMessage; this only reads what is already cached.
    queryFn: () => qc.getQueryData<MemoryCandidate[]>(key) ?? [],
    staleTime: Infinity,
    gcTime: Infinity,
  });
  const savedKey = keys.savedMemories(conversationId);
  const saved = useQuery({
    queryKey: savedKey,
    queryFn: () => qc.getQueryData<MemoryCandidate[]>(savedKey) ?? [],
    staleTime: Infinity,
    gcTime: Infinity,
  });
  const [confirmation, setConfirmation] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);

  const remove = (id: string) =>
    qc.setQueryData<MemoryCandidate[]>(key, (list = []) => list.filter((o) => o.id !== id));

  return (
    <>
      {saved.data?.map((memory) => (
        <SavedMemoryNote
          key={memory.id}
          memory={memory}
          onEdited={(value) => {
            qc.setQueryData<MemoryCandidate[]>(savedKey, (list = []) =>
              list.map((m) => (m.id === memory.id ? { ...m, value } : m)),
            );
            qc.invalidateQueries({ queryKey: keys.memories });
            setConfirmation("Memory updated.");
          }}
          onUndone={() => {
            qc.setQueryData<MemoryCandidate[]>(savedKey, (list = []) => list.filter((m) => m.id !== memory.id));
            qc.invalidateQueries({ queryKey: keys.memories });
            setConfirmation(`I won’t remember “${memory.value}”.`);
          }}
        />
      ))}
      {offers.data?.map((offer) => (
        <MemoryOfferCard
          key={offer.id}
          offer={offer}
          onDecided={(decision) => {
            remove(offer.id);
            if (decision === "confirm") {
              qc.invalidateQueries({ queryKey: keys.memories });
              setConfirmed(true);
            }
            setConfirmation(
              decision === "confirm"
                ? "I’ll remember that. You can change or forget it in Memories."
                : "I won’t save that.",
            );
          }}
        />
      ))}
      {confirmation && (
        <p className="memory-confirmation" role="status">
          {confirmation}
        </p>
      )}
      {/* Saved memories here were saved during this visit ("Can you remember...?"). */}
      <AccountHint when={confirmed || (saved.data?.length ?? 0) > 0} />
    </>
  );
}

function SavedMemoryNote({
  memory,
  onEdited,
  onUndone,
}: {
  memory: MemoryCandidate;
  onEdited: (value: string) => void;
  onUndone: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The saved phrase is the extractor's reading of what was said; it can be
  // corrected here, as on the Memories page, without undoing and repeating it.
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(memory.value);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const value = draft.trim();
    if (!value) return setError("Please enter the detail to remember.");
    if (value === memory.value) return setEditing(false);
    setBusy(true);
    setError(null);
    try {
      await api.updateMemory(memory.id, value);
      onEdited(value);
      setEditing(false);
    } catch (err) {
      // The backend refuses sensitive details with a readable message.
      setError((err as ApiError).message || "We could not change this memory. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const undo = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.deleteMemory(memory.id);
      onUndone();
    } catch {
      setError("I couldn’t undo that. You can forget it in Memories.");
      setBusy(false);
    }
  };

  return (
    <section className="memory-saved" aria-label="Saved to your memories">
      <p className="chat-card-lead">
        <MenuIcon name="memories" />
        <span>
          Saved to your <Link href="/chat/memories">memories</Link>
          {memory.subject === "care_recipient" && " about the person you care for"}:
        </span>
      </p>
      {editing ? (
        <form className="rename-form" onSubmit={save}>
          <label htmlFor={`saved-memory-${memory.id}`}>Change this memory</label>
          <input
            id={`saved-memory-${memory.id}`}
            className="text-input"
            value={draft}
            maxLength={500}
            autoFocus
            aria-invalid={Boolean(error)}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
          />
          <div className="actions">
            <button type="submit" className="btn btn-primary" disabled={busy}>
              Save
            </button>
            <button type="button" className="btn" disabled={busy} onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <>
          <p className="memory-value">{memory.value}</p>
          <div className="actions">
            <button
              className="btn"
              disabled={busy}
              aria-label={`Edit: ${memory.value}`}
              onClick={() => {
                setDraft(memory.value);
                setError(null);
                setEditing(true);
              }}
            >
              Edit
            </button>
            <button className="btn" disabled={busy} onClick={undo} aria-label={`Undo: ${memory.value}`}>
              Undo
            </button>
          </div>
        </>
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

function MemoryOfferCard({
  offer,
  onDecided,
}: {
  offer: MemoryCandidate;
  onDecided: (d: "confirm" | "reject") => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const decide = async (decision: "confirm" | "reject") => {
    setBusy(true);
    setError(null);
    try {
      await api.decideMemory(offer.id, decision);
      onDecided(decision);
    } catch {
      setError("I couldn’t save that choice. Please try again.");
      setBusy(false);
    }
  };

  return (
    <section className="memory-offer" aria-label="Remember this?">
      <p className="chat-card-lead">
        <MenuIcon name="memories" />
        <span>{memoryOfferQuestion(offer)}</span>
      </p>
      <p className="memory-value">{offer.value}</p>
      <div className="actions">
        <button className="btn btn-primary" disabled={busy} onClick={() => decide("confirm")}>
          Yes, remember this
        </button>
        <button className="btn" disabled={busy} onClick={() => decide("reject")}>
          No, do not save it
        </button>
      </div>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
