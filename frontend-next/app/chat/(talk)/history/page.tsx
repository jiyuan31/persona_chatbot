"use client";

import { useEffect, useRef } from "react";
import { ConversationList } from "@/components/ConversationList";
import { HistoryTabs } from "@/components/HistoryTabs";

/** History (the Chat tabs): every saved conversation, newest first, to find and
    reopen; its second tab is the summaries kept of them. */
export default function HistoryPage() {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  return (
    <>
      {/* The tab above (ChatTopBar) shows where you are; the heading is for
          screen readers, and where focus lands on arrival. A title bar here
          repeated the tab's name. */}
      <h2 ref={heading} tabIndex={-1} className="sr-only">
        History
      </h2>
      <ConversationList asPage top={<HistoryTabs current="conversations" />} />
    </>
  );
}
