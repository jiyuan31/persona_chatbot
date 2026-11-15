"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { usePrivateRetentionHours } from "@/hooks/usePrivateSession";
import { api } from "@/lib/api";
import { keys } from "@/lib/queryKeys";
import { moodNoteKind } from "@/lib/caregiving";
import type { ConversationFocus, PrivacyMode, SessionType } from "@/lib/types";
import { SESSION_LABELS } from "./SessionStart";

const hoursText = (hours: number | null) =>
  hours === null ? "a few hours" : hours === 1 ? "1 hour" : `${hours} hours`;

/** "Start a new conversation": saved or private. Shown before the first message. */
export function PrivacyChoice({
  onChoose,
  recommended = "saved",
}: {
  onChoose: (mode: PrivacyMode) => void;
  /** Listed first and highlighted (private for journaling). */
  recommended?: PrivacyMode;
}) {
  const hours = usePrivateRetentionHours();
  const options = [
    {
      mode: "saved" as const,
      label: "Save this conversation",
      description: "It is added to your history so you can come back to it.",
    },
    {
      mode: "ephemeral" as const,
      label: "Private session — do not save after I leave",
      description: `It is not added to your history and is deleted when you leave it, or ${hoursText(hours)} after your last message.`,
    },
  ].sort((a, b) => Number(b.mode === recommended) - Number(a.mode === recommended));
  return (
    <section className="privacy-choice" aria-labelledby="privacy-choice-title">
      <h3 id="privacy-choice-title">Start a new conversation</h3>
      {/* Two options with very different lengths: stacked reads better than side by side. */}
      <div className="privacy-options privacy-options-stacked">
        {options.map((o) => (
          <button
            key={o.mode}
            className={o.mode === recommended ? "btn btn-primary privacy-option" : "btn privacy-option"}
            onClick={() => onChoose(o.mode)}
          >
            <span className="choice-label">
              {o.label}
              {o.mode === recommended && recommended === "ephemeral" ? " (recommended for reflecting)" : ""}
            </span>
            <span className="choice-description">{o.description}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
/** Always-visible statement of the current mode, with exactly what is kept. */
export function PrivacyBanner({
  mode,
  sessionType = "talk",
  focus = "self",
  onEnd,
}: {
  mode: PrivacyMode;
  sessionType?: SessionType;
  /** "care" for a "Help caring for someone" conversation. */
  focus?: ConversationFocus;
  /** Present once a private conversation exists on the server. */
  onEnd?: () => Promise<void>;
}) {
  const hours = usePrivateRetentionHours();
  // Private sessions never record mood, so only saved conversations need a
  // line about it.
  const moodNote = moodNoteKind(mode, sessionType, focus);
  const settings = useQuery({
    queryKey: keys.memories,
    queryFn: api.memories,
    enabled: moodNote !== null,
  });
  const [confirming, setConfirming] = useState(false);
  const [ending, setEnding] = useState(false);

  // What the user chose to do, shown with the mode (talking freely needs no label).
  const purpose = sessionType !== "talk" && <span className="session-label">{SESSION_LABELS[sessionType]} · </span>;
  const journalNote = sessionType === "journal" && (
    <p className="journal-note">
      A space to reflect, not therapy. I’ll listen and reflect back what you share, and only give advice if you ask.
      {mode === "saved" && settings.data?.mood_tracking_enabled && (
        <>
          {" "}
          Your mood may be noted to show trends over time. You can turn this off in{" "}
          <Link href="/chat/memories">Memories</Link>.
        </>
      )}
    </p>
  );
  // Caregivers should know what is recorded before they talk (CareMirror,
  // Shi et al. 2026, §7.2.1: not knowing makes people hold back).
  const careNote = moodNote === "care" && settings.data?.mood_tracking_enabled && (
    <p className="journal-note">
      Mood may be noted to offer support. Change in <Link href="/chat/memories">Memories</Link>.
    </p>
  );

  // Everyone else's saved conversations note mood too, and a long low run can
  // lead to a gentle support offer (backend/gmmar/caregiving.py, low mood).
  const generalNote = moodNote === "general" && settings.data?.mood_tracking_enabled && (
    <p className="journal-note">
      Mood may be noted to offer support. Change in <Link href="/chat/memories">Memories</Link>.
    </p>
  );

  if (mode === "saved") {
    return (
      <div className="privacy-banner" role="note">
        <p>
          {purpose}
          <strong>Saved conversation</strong>
          {/* Shortened on a phone (styles/layout.css), where the conversation needs the room. */}
          <span className="banner-detail">: this conversation is added to your history.</span>
        </p>
        {journalNote}
        {careNote}
        {generalNote}
      </div>
    );
  }

  return (
    <div className="privacy-banner private" role="note" aria-label="Private session">
      <p>
        {purpose}
        <strong>Private session</strong>
        <span className="banner-detail">: This conversation will not be added to your history.</span>
      </p>
      {journalNote}
      <details>
        <summary>What is kept, and for how long?</summary>
        <ul>
          <li>
            Your messages and the replies are stored on our server only so this conversation can work. They are
            permanently deleted when you end the session or leave it. If you just close the window, they are deleted
            automatically {hoursText(hours)} after your last message.
          </li>
          <li>
            Nothing from this session is used to create memories or summaries, or to personalize future
            conversations, and your mood is not noted. Saved memories are not used here either. Your assistant’s name
            and speaking style still apply.
          </li>
          <li>
            Safety checks still run on every message. If a message raises a safety concern, a short safety record is
            kept with your account: the type and level of concern and the time, not your words.
          </li>
          <li>
            To reply, your messages are sent to our AI provider (Google Gemini), which handles them under its own
            data policies.
          </li>
          <li>Our server’s technical logs note when requests were made, not what you wrote.</li>
        </ul>
      </details>
      {onEnd &&
        (confirming ? (
          <div className="actions" role="group" aria-label="End private session?">
            <span>End now? The conversation will be deleted and cannot be recovered.</span>
            <button
              className="btn btn-danger"
              disabled={ending}
              onClick={async () => {
                setEnding(true);
                await onEnd();
              }}
            >
              {ending ? "Ending…" : "Yes, end and delete"}
            </button>
            <button className="btn" disabled={ending} autoFocus onClick={() => setConfirming(false)}>
              Keep chatting
            </button>
          </div>
        ) : (
          <div className="actions">
            <button className="btn" onClick={() => setConfirming(true)}>
              End private session
            </button>
          </div>
        ))}
    </div>
  );
}
