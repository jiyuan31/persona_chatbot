"use client";

import { useParams } from "next/navigation";
import { ChatPanel } from "@/components/ChatPanel";

export default function ConversationPage() {
  const { conversationId } = useParams<{ conversationId: string }>();
  // key forces a clean panel (focus, scroll, draft) when the selection changes
  return <ChatPanel key={conversationId} conversationId={conversationId} />;
}
