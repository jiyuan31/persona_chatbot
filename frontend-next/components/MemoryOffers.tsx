"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import { memoryOfferQuestion } from "@/lib/memories";
import { keys } from "@/lib/queryKeys";
import type { MemoryCandidate } from "@/lib/types";

/**
 * "Would you like me to remember this?" cards for candidates returned by
 * /chat. Nothing is saved until the user confirms (the backend keeps them pending).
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
  const [confirmation, setConfirmation] = useState<string | null>(null);

  const remove = (id: string) =>
    qc.setQueryData<MemoryCandidate[]>(key, (list = []) => list.filter((o) => o.id !== id));

  return (
    <>
      {offers.data?.map((offer) => (
        <MemoryOfferCard
          key={offer.id}
          offer={offer}
          onDecided={(decision) => {
            remove(offer.id);
            if (decision === "confirm") qc.invalidateQueries({ queryKey: keys.memories });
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
    </>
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
      <p>{memoryOfferQuestion(offer)}</p>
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
