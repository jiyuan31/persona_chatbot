"use client";

import { useMutation, useMutationState, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { keys } from "@/lib/queryKeys";
import type { ChatInteraction, ConversationDetail, MemoryCandidate } from "@/lib/types";

/** `interaction` is set when a reply control was pressed; `text` is its label. */
export type SendVars = { conversationId: string; text: string; tempId: string; interaction?: ChatInteraction };

/**
 * Race safety by design: every cache write targets the conversation the
 * message was SENT FROM, never "whatever is currently visible". A slow reply
 * therefore lands in its own conversation even after the user switches away.
 */
export function useSendMessage() {
  const qc = useQueryClient();
  return useMutation({
    mutationKey: ["send"],
    mutationFn: ({ conversationId, text, interaction }: SendVars) =>
      api.sendMessage(conversationId, text, interaction),
    onMutate: async ({ conversationId, text, tempId, interaction }) => {
      await qc.cancelQueries({ queryKey: keys.detail(conversationId) });
      qc.setQueryData<ConversationDetail>(
        keys.detail(conversationId),
        (d) =>
          d && {
            ...d,
            messages: [
              ...d.messages,
              {
                id: tempId,
                role: "user",
                content: text,
                created_at: new Date().toISOString(),
                metadata: { pending: true, interaction },
              },
            ],
          },
      );
    },
    onSuccess: (res, { conversationId, tempId }) => {
      qc.setQueryData<ConversationDetail>(
        keys.detail(conversationId),
        (d) =>
          d && {
            ...d,
            title: res.conversation_title ?? d.title,
            status: d.status === "archived" ? "active" : d.status, // sending restores it
            messages: [
              ...d.messages.filter((m) => m.id !== tempId),
              ...(res.user_message ? [res.user_message] : []),
              ...(res.assistant_message ? [res.assistant_message] : []),
            ],
          },
      );
      if (res.memory_candidates?.length) {
        qc.setQueryData<MemoryCandidate[]>(keys.memoryOffers(conversationId), (offers = []) => [
          ...offers,
          ...res.memory_candidates.filter((c) => !offers.some((o) => o.id === c.id)),
        ]);
      }
      qc.invalidateQueries({ queryKey: keys.lists });
    },
    onError: (_err, { conversationId, tempId }) => {
      qc.setQueryData<ConversationDetail>(
        keys.detail(conversationId),
        (d) =>
          d && {
            ...d,
            messages: d.messages.map((m) =>
              // Keep the interaction so "Try again" repeats the same control.
              m.id === tempId ? { ...m, metadata: { failed: true, interaction: m.metadata.interaction } } : m,
            ),
          },
      );
    },
  });
}

/** IDs of conversations with a reply in flight. Other conversations stay usable. */
export function useSendingIds(): string[] {
  return useMutationState({
    filters: { mutationKey: ["send"], status: "pending" },
    select: (m) => (m.state.variables as SendVars).conversationId,
  });
}
