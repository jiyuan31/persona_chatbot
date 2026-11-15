"use client";

import { useMutation, useMutationState, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { withoutEditedTurn } from "@/lib/editing";
import { keys } from "@/lib/queryKeys";
import type { ChatInteraction, CheckInMood, ConversationDetail, MemoryCandidate, MoodSource } from "@/lib/types";

/**
 * `interaction` is set when a reply control was pressed; `text` is its label.
 * `checkInMood` is set when a caregiver check-in mood button was pressed;
 * `text` is the sentence it sends.
 * `replaces` is the id of the last user message when the user edited it: that
 * message and its reply are replaced by this one.
 */
export type SendVars = {
  conversationId: string;
  text: string;
  tempId: string;
  interaction?: ChatInteraction;
  checkInMood?: CheckInMood;
  /** Where that mood button was ("check_in" when not set). */
  moodSource?: MoodSource;
  replaces?: string;
};

/** Id of the reply shown while it is being written, until the saved one replaces it. */
export const streamingReplyId = (tempId: string) => `${tempId}-reply`;

/**
 * Race safety by design: every cache write targets the conversation the
 * message was SENT FROM, never "whatever is currently visible". A slow reply
 * therefore lands in its own conversation even after the user switches away.
 */
export function useSendMessage() {
  const qc = useQueryClient();

  /**
   * Shows the reply written so far. The whole text is set each time, so a
   * refetch that drops the bubble part-way cannot leave only a fragment.
   */
  const showStreamed = (conversationId: string, tempId: string, content: string) =>
    qc.setQueryData<ConversationDetail>(keys.detail(conversationId), (d) => {
      if (!d) return d;
      const id = streamingReplyId(tempId);
      if (d.messages.some((m) => m.id === id)) {
        return { ...d, messages: d.messages.map((m) => (m.id === id ? { ...m, content } : m)) };
      }
      return {
        ...d,
        messages: [
          ...d.messages,
          { id, role: "assistant", content, created_at: new Date().toISOString(), metadata: { streaming: true } },
        ],
      };
    });

  return useMutation({
    mutationKey: ["send"],
    mutationFn: ({ conversationId, text, interaction, checkInMood, moodSource, tempId, replaces }: SendVars) => {
      let written = "";
      return api.streamMessage(
        conversationId,
        text,
        interaction,
        (piece) => {
          written += piece;
          showStreamed(conversationId, tempId, written);
        },
        replaces,
        checkInMood,
        moodSource,
      );
    },
    onMutate: async ({ conversationId, text, tempId, interaction, checkInMood, moodSource, replaces }) => {
      await qc.cancelQueries({ queryKey: keys.detail(conversationId) });
      qc.setQueryData<ConversationDetail>(keys.detail(conversationId), (d) => {
        if (!d) return d;
        return {
          ...d,
          messages: [
            // An edit replaces the old message and everything after it (its reply).
            ...withoutEditedTurn(d.messages, replaces),
            {
              id: tempId,
              role: "user",
              content: text,
              created_at: new Date().toISOString(),
              metadata: { pending: true, interaction, check_in_mood: checkInMood, mood_source: moodSource },
            },
          ],
        };
      });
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
              // The saved reply replaces the streamed text, which was not final.
              ...d.messages.filter((m) => m.id !== tempId && m.id !== streamingReplyId(tempId)),
              ...(res.user_message ? [res.user_message] : []),
              ...(res.assistant_message ? [res.assistant_message] : []),
            ],
          },
      );
      if (res.saved_memories?.length) {
        qc.setQueryData<MemoryCandidate[]>(keys.savedMemories(conversationId), (saved = []) => [
          ...saved,
          ...res.saved_memories!.filter((c) => !saved.some((s) => s.id === c.id)),
        ]);
        qc.invalidateQueries({ queryKey: keys.memories });
      }
      if (res.memory_candidates?.length) {
        qc.setQueryData<MemoryCandidate[]>(keys.memoryOffers(conversationId), (offers = []) => [
          ...offers,
          ...res.memory_candidates.filter((c) => !offers.some((o) => o.id === c.id)),
        ]);
      }
      qc.invalidateQueries({ queryKey: keys.lists });
    },
    onError: (_err, { conversationId, tempId, replaces }) => {
      if (replaces) {
        // The server applies an edit all at once or not at all, so show what
        // it has now. The caller puts the edited text back in the message box.
        qc.setQueryData<ConversationDetail>(
          keys.detail(conversationId),
          (d) =>
            d && { ...d, messages: d.messages.filter((m) => m.id !== tempId && m.id !== streamingReplyId(tempId)) },
        );
        qc.invalidateQueries({ queryKey: keys.detail(conversationId) });
        return;
      }
      qc.setQueryData<ConversationDetail>(
        keys.detail(conversationId),
        (d) =>
          d && {
            ...d,
            messages: d.messages
              // A reply cut off part-way is not kept.
              .filter((m) => m.id !== streamingReplyId(tempId))
              .map((m) =>
                // Keep the interaction (or mood) so "Try again" repeats the same button.
                m.id === tempId
                  ? {
                      ...m,
                      metadata: {
                        failed: true,
                        interaction: m.metadata.interaction,
                        check_in_mood: m.metadata.check_in_mood,
                        mood_source: m.metadata.mood_source,
                      },
                    }
                  : m,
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
