"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ChatPanel } from "@/components/ChatPanel";
import { onNewConversation } from "@/lib/newConversation";

/** `?from=<journal entry id>`: start from a saved summary ("New chat from this summary" on Saved summaries). */
function NewConversation() {
  const from = useSearchParams().get("from");
  // The panel stays on this page after its first message, showing the new
  // conversation at /chat/<id>. Coming back to /chat/new ("New chat") must
  // then start a fresh panel, not keep that conversation.
  const pathname = usePathname();
  const [seenPath, setSeenPath] = useState(pathname);
  const [round, setRound] = useState(0);
  if (pathname !== seenPath) {
    setSeenPath(pathname);
    if (pathname === "/chat/new") setRound((r) => r + 1);
  }
  // "New conversation" clicked while this page is open: the address does not
  // change, so start afresh here (lib/newConversation.ts).
  useEffect(() => onNewConversation(() => setRound((r) => r + 1)), []);
  return <ChatPanel key={`${from ?? "new"}-${round}`} conversationId={null} contextEntryId={from} />;
}

export default function NewConversationPage() {
  return (
    <Suspense>
      <NewConversation />
    </Suspense>
  );
}
