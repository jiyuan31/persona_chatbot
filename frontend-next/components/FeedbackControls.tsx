"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { FEEDBACK_REASONS, MAXIMUM_COMMENT_LENGTH } from "@/lib/feedback";
import { keys } from "@/lib/queryKeys";
import { MenuIcon } from "./MenuIcons";
import type { ConversationDetail, FeedbackReason, MessageFeedback } from "@/lib/types";

type Props = {
  conversationId: string;
  messageId: string;
  feedback: MessageFeedback | null | undefined;
};

type Change = { feedback: MessageFeedback | null; status: string };

/** How long a confirmation stays; errors stay until the next try. */
const CONFIRMATION_MS = 5000;

/**
 * 👍 / 👎 under a reply. 👎 is saved at once, then offers optional reasons,
 * so a rating counts even when the user skips them. Pressing the same
 * button again removes the rating.
 */
export function FeedbackControls({ conversationId, messageId, feedback }: Props) {
  const qc = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [reasons, setReasons] = useState<FeedbackReason[]>([]);
  const [comment, setComment] = useState("");
  const [status, setStatus] = useState<{ text: string; error: boolean } | null>(null);

  useEffect(() => {
    if (!status || status.error) return;
    const timer = setTimeout(() => setStatus(null), CONFIRMATION_MS);
    return () => clearTimeout(timer);
  }, [status]);

  const setCached = (next: MessageFeedback | null) =>
    qc.setQueryData<ConversationDetail>(
      keys.detail(conversationId),
      (d) => d && { ...d, messages: d.messages.map((m) => (m.id === messageId ? { ...m, feedback: next } : m)) },
    );

  const save = useMutation({
    mutationFn: ({ feedback: next }: Change) =>
      next ? api.rateReply(messageId, next) : api.removeRating(messageId).then(() => null),
    // Shown at once; put back if saving fails.
    onMutate: ({ feedback: next }) => {
      const previous = feedback ?? null;
      setCached(next);
      return { previous };
    },
    onSuccess: (saved, { status: done }) => {
      setCached(saved ?? null);
      setStatus({ text: done, error: false });
    },
    onError: (_err, _vars, context) => {
      setCached(context?.previous ?? null);
      setStatus({ text: "Your rating could not be saved. Please try again.", error: true });
    },
  });

  const rating = feedback?.rating ?? null;

  const thumbsUp = () => {
    setAsking(false);
    if (rating === 1) save.mutate({ feedback: null, status: "Rating removed." });
    else save.mutate({ feedback: { rating: 1, reasons: [], comment: null }, status: "Thanks for your feedback." });
  };

  const thumbsDown = () => {
    if (rating === -1) {
      setAsking(false);
      save.mutate({ feedback: null, status: "Rating removed." });
      return;
    }
    setReasons([]);
    setComment("");
    setAsking(true);
    save.mutate({ feedback: { rating: -1, reasons: [], comment: null }, status: "Thanks. You can tell us what went wrong." });
  };

  const sendReasons = () => {
    setAsking(false);
    save.mutate({
      feedback: { rating: -1, reasons, comment: comment.trim() || null },
      status: "Thanks for your feedback.",
    });
  };

  const toggle = (code: FeedbackReason) =>
    setReasons((chosen) => (chosen.includes(code) ? chosen.filter((c) => c !== code) : [...chosen, code]));

  return (
    <div className="feedback">
      {/* Quiet, in the bubble's right corner: rating is optional, replying is not. */}
      <div className="feedback-buttons" role="group" aria-label="Rate this reply">
        <span className={`feedback-status${status?.error ? " error" : ""}`} role="status">
          {status?.text}
        </span>
        <button
          type="button"
          className="feedback-icon"
          aria-pressed={rating === 1}
          aria-label="Helpful reply"
          title="Helpful"
          onClick={thumbsUp}
          disabled={save.isPending}
        >
          <MenuIcon name="thumbUp" />
        </button>
        <button
          type="button"
          className="feedback-icon"
          aria-pressed={rating === -1}
          aria-label="Not helpful reply"
          title="Not helpful"
          onClick={thumbsDown}
          disabled={save.isPending}
        >
          <MenuIcon name="thumbDown" />
        </button>
      </div>

      {asking && (
        <div className="feedback-reasons" role="group" aria-label="What went wrong? (optional)">
          <p>What went wrong? Choose any that fit, or skip.</p>
          <div className="feedback-reason-list">
            {FEEDBACK_REASONS.map(({ code, label }) => (
              <button
                key={code}
                type="button"
                className="btn"
                aria-pressed={reasons.includes(code)}
                onClick={() => toggle(code)}
              >
                {label}
              </button>
            ))}
          </div>
          <label className="feedback-comment">
            Anything else? (optional)
            <textarea
              value={comment}
              maxLength={MAXIMUM_COMMENT_LENGTH}
              rows={2}
              onChange={(e) => setComment(e.target.value)}
            />
          </label>
          <div className="feedback-reason-actions">
            <button type="button" className="btn btn-primary" onClick={sendReasons} disabled={save.isPending}>
              Send
            </button>
            <button type="button" className="btn" onClick={() => setAsking(false)}>
              Skip
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
