"use client";

import { ChatTopBar } from "@/components/ChatTopBar";

/**
 * The Chat section (main menu: Chat): New conversation, History and Saved
 * memories across the top (components/ChatTopBar.tsx), then the page: a
 * conversation, History (conversations and summaries), or Memories. The list used
 * to sit beside the page; with the main menu that made three columns. The
 * URLs are unchanged: (talk) is a route group.
 */
export default function ChatSectionLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="chat-shell">
      <ChatTopBar />
      <div className="panel chat-pane">{children}</div>
    </div>
  );
}
