"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { mediaUrl } from "@/lib/media";
import type { ChatMessage } from "@/lib/types";
import { SourceNote } from "./SourceNote";

type Props = {
  message: ChatMessage;
  assistantName: string;
  avatarUrl?: string | null;
  onRetry: (m: ChatMessage) => void;
  onRemove: (m: ChatMessage) => void;
};

export function MessageBubble({ message: m, assistantName, avatarUrl, onRetry, onRemove }: Props) {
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
          <img src={thumb} alt="" width={28} height={28} style={{ borderRadius: "50%", marginRight: 8, verticalAlign: "middle" }} />
        )}
        {isUser ? "You" : assistantName}
      </div>
      {/* Raw HTML stays disabled (react-markdown default). */}
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
      {!isUser && <SourceNote metadata={m.metadata} />}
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
