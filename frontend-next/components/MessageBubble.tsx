"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { mediaUrl } from "@/lib/media";
import { labelBoldHeadings } from "@/lib/replyText";
import type { ChatMessage } from "@/lib/types";
import { canRate } from "@/lib/feedback";
import { FeedbackControls } from "./FeedbackControls";
import { GroupOffer } from "./GroupOffer";
import { MenuIcon } from "./MenuIcons";
import { ReminderProposalCard } from "./ReminderProposalCard";
import { SourceNote } from "./SourceNote";

type Props = {
  message: ChatMessage;
  assistantName: string;
  avatarUrl?: string | null;
  onRetry: (m: ChatMessage) => void;
  onRemove: (m: ChatMessage) => void;
  /** Set only on the user's last message, when it can be edited. */
  onEdit?: (m: ChatMessage) => void;
  /** This message is being edited in the message box. */
  editing?: boolean;
  /** Set for a conversation's messages; its saved replies can be rated. */
  conversationId?: string;
  /** Set when replies can be read aloud: a Listen / Stop button on each reply. */
  speech?: { speaking: boolean; onToggle: (m: ChatMessage) => void };
  /** Cautions earlier replies showed in full (lib/grounding.ts `earlierNotes`): shown short here. */
  notesShownBefore?: ReadonlySet<string>;
};

export function MessageBubble({
  message: m,
  assistantName,
  avatarUrl,
  onRetry,
  onRemove,
  onEdit,
  editing,
  conversationId,
  speech,
  notesShownBefore,
}: Props) {
  const isUser = m.role === "user";
  const caution = !isUser && m.metadata?.safety_level && m.metadata.safety_level !== "none";
  const thumb = mediaUrl(avatarUrl);
  return (
    <article
      className={`bubble ${isUser ? "user" : "assistant"}${caution ? " caution" : ""}`}
      // Still being written: assistive technology waits for the final reply.
      aria-busy={m.metadata?.streaming || undefined}
    >
      <div className="who">
        {!isUser && thumb && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={thumb} alt="" width={36} height={36} style={{ borderRadius: "50%", marginRight: 8, verticalAlign: "middle" }} />
        )}
        {isUser ? "You" : assistantName}
      </div>
      {/* Raw HTML stays disabled (react-markdown default). */}
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{isUser ? m.content : labelBoldHeadings(m.content)}</ReactMarkdown>
      {!isUser && <SourceNote metadata={m.metadata} shownBefore={notesShownBefore} />}
      {!isUser && m.metadata?.weather && (
        // Real figures, and which place they are for: a wrong Bethlehem shows here.
        <p className="weather-source">
          Weather for {m.metadata.weather.place}, from {m.metadata.weather.source} at{" "}
          {m.metadata.weather.checked_at}.
        </p>
      )}
      {speech && !isUser && !m.metadata?.streaming && m.content.trim() && (
        <div className="message-actions">
          <button
            type="button"
            className="btn btn-with-icon listen-button"
            onClick={() => speech.onToggle(m)}
            aria-label={speech.speaking ? "Stop reading this reply" : "Listen to this reply"}
          >
            <MenuIcon name={speech.speaking ? "stop" : "speaker"} />
            {speech.speaking ? "Stop" : "Listen"}
          </button>
        </div>
      )}
      {!isUser && m.metadata?.group_offer && <GroupOffer messageId={m.id} kind={m.metadata.group_offer} />}
      {!isUser && m.metadata?.reminder_proposal && (
        <ReminderProposalCard messageId={m.id} proposal={m.metadata.reminder_proposal} conversationId={conversationId} />
      )}
      {conversationId && canRate(m) && (
        <FeedbackControls conversationId={conversationId} messageId={m.id} feedback={m.feedback} />
      )}
      {editing ? (
        <p className="editing-note">Editing in the message box below</p>
      ) : (
        onEdit && (
          <div className="message-actions">
            {/* A word as well as the pencil: a lone icon had only a hover hint,
                which phones never show. */}
            <button
              type="button"
              className="btn btn-with-icon"
              onClick={() => onEdit(m)}
              aria-label="Edit your last message"
            >
              <MenuIcon name="pencil" />
              Edit
            </button>
          </div>
        )
      )}
      {m.metadata?.failed && (
        <div className="failed" role="alert">
          <span>Not sent.</span>
          <button className="btn" onClick={() => onRetry(m)}>
            Try again
          </button>
          <button className="btn" onClick={() => onRemove(m)}>
            Remove
          </button>
        </div>
      )}
    </article>
  );
}
