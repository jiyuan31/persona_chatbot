"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ChatPanel } from "@/components/ChatPanel";

/** `?from=<journal entry id>`: start from a saved summary ("New chat from this summary" on Saved summaries). */
function NewConversation() {
  const from = useSearchParams().get("from");
  return <ChatPanel key={from ?? "new"} conversationId={null} contextEntryId={from} />;
}

export default function NewConversationPage() {
  return (
    <Suspense>
      <NewConversation />
    </Suspense>
  );
}
