"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ChatPanel } from "@/components/ChatPanel";
import { onNewConversation } from "@/lib/newConversation";

/**
 * `?from=<journal entry id>`: start from a saved summary ("New chat from this
 * summary" on Saved summaries). `?photo=<photo id>`: talk about an album photo
 * ("Talk about this photo" on the Photo album).
 */
function NewConversation() {
  const params = useSearchParams();
  const from = params.get("from");
  const photo = params.get("photo");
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
  // What it started from, kept: once the first message is sent the address
  // becomes /chat/<id> without ?from / ?photo, and keying the panel on the
  // address then swapped the new conversation for an empty start screen.
  // A new ?from / ?photo (opened again from the album or Saved summaries)
  // starts afresh.
  const [start, setStart] = useState({ from, photo });
  if ((from || photo) && (from !== start.from || photo !== start.photo)) {
    setStart({ from, photo });
    setRound((r) => r + 1);
  }
  return (
    <ChatPanel
      key={`${start.from ?? start.photo ?? "new"}-${round}`}
      conversationId={null}
      contextEntryId={start.from}
      contextPhotoId={start.photo}
    />
  );
}

export default function NewConversationPage() {
  return (
    <Suspense>
      <NewConversation />
    </Suspense>
  );
}
