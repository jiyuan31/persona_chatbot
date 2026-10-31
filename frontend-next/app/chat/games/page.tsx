"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { GamePanel } from "@/components/GamePanel";
import { getActiveGame } from "@/lib/activeGame";

/**
 * Games on their own, for people who came to play rather than to chat.
 * These games belong to no conversation, so nothing is added to the
 * conversation list. (A game started from the buttons under a reply still
 * opens inside that conversation, as a break from it.)
 */
export default function GamesPage() {
  const router = useRouter();
  // An unfinished game from this page, offered on return (also after a reload).
  const [paused, setPaused] = useState<string | null>(null);
  const [resume, setResume] = useState<string | null>(null);

  useEffect(() => setPaused(getActiveGame(null)), []);

  return (
    <>
      <header className="panel-header">
        <Link className="btn back-link" href="/chat">
          ← Conversations
        </Link>
        <h2>Games</h2>
      </header>

      {paused && !resume && (
        <div className="notice game-resume">
          <span>You have a game in progress.</span>
          <button className="btn btn-primary" onClick={() => setResume(paused)}>
            Resume game
          </button>
        </div>
      )}

      <GamePanel
        // Re-mount to open the paused game instead of the menu.
        key={resume ?? "menu"}
        conversationId={null}
        resumeSessionId={resume}
        closeLabel="Back to conversations"
        onClose={() => router.push("/chat")}
      />
    </>
  );
}
