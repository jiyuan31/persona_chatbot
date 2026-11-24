"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { usePrivateRetentionHours } from "@/hooks/usePrivateSession";
import { api } from "@/lib/api";
import { keys } from "@/lib/queryKeys";
import { MenuIcon } from "./MenuIcons";
import { moodNoteKind } from "@/lib/caregiving";
import { pageQueries } from "@/lib/pageQueries";
import type { ConversationFocus, PrivacyMode, SessionType } from "@/lib/types";
import { OptionBody } from "./SessionStart";

/**
 * Wellbeing's Your mood tab, opened at its Mood tracking switch (scrolled
 * into view and focused there): the banners' "Turn this off in Wellbeing"
 * says what it is for, and one more tap does it. The switch sits beside the
 * moods it controls; Memories only points to it.
 */
export const MOOD_SETTING_HREF = "/chat/mood#mood-tracking";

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
  // Short titles; what each one means is in its description. "Private
  // session — do not save after I leave" wrapped beside its description.
  const options = [
    {
      mode: "saved" as const,
      icon: "history" as const,
      // The banner's own name for it. Not "Save this conversation": that read
      // as saving something now, but nothing is kept until the first message.
      label: "Saved conversation",
      description: "Kept in your history once you send a message, so you can come back to it.",
    },
    {
      mode: "ephemeral" as const,
      icon: "private" as const,
      label: "Private session",
      description: `Not added to your history. Deleted when you leave it, or ${hoursText(hours)} after your last message.`,
    },
  ].sort((a, b) => Number(b.mode === recommended) - Number(a.mode === recommended));
  return (
    <section className="privacy-choice" aria-labelledby="privacy-choice-title">
      <h3 id="privacy-choice-title">Start a new conversation</h3>
      {/* The start screen's rows: icon, title over description, arrow. Both drawn
          alike (a dark one read as already chosen); the recommended one is first,
          and journaling's says why. */}
      <div className="privacy-options privacy-options-stacked">
        {options.map((o) => (
          <button key={o.mode} className="btn privacy-option" onClick={() => onChoose(o.mode)}>
            <OptionBody
              icon={o.icon}
              title={
                <>
                  {o.label}
                  {o.mode === "ephemeral" && recommended === "ephemeral" && (
                    <span className="option-tag">Recommended for reflecting</span>
                  )}
                </>
              }
              description={o.description}
            />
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
  compact = false,
}: {
  mode: PrivacyMode;
  sessionType?: SessionType;
  /** "care" for a "Help caring for someone" conversation. */
  focus?: ConversationFocus;
  /** Present once a private conversation exists on the server. */
  onEnd?: () => Promise<void>;
  /** True once the conversation has a message: the short line shortens and the notes fold into the list. */
  compact?: boolean;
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
  // A saved conversation's "What is kept?" says how long, which for a guest
  // depends on the account (the same setting the Account page shows).
  const me = useQuery({ ...pageQueries.me, enabled: mode === "saved" });
  const authConfig = useQuery({ ...pageQueries.authConfig, enabled: mode === "saved" });
  const guestDays = me.data?.user?.account_type === "guest" ? authConfig.data?.guest_data_retention_days : undefined;
  const [confirming, setConfirming] = useState(false);
  const [ending, setEnding] = useState(false);
  // "What is kept?" opened: the notes move into the list (below).
  const [open, setOpen] = useState(false);

  const journalNote = sessionType === "journal" && (
    <p className="journal-note">
      A space to reflect, not therapy. I’ll listen and reflect back what you share, and only give advice if you ask.
      {mode === "saved" && settings.data?.mood_tracking_enabled && (
        <>
          {" "}
          Your mood may be noted to show trends over time. <Link className="tap-target" href={MOOD_SETTING_HREF}>Turn this off in Wellbeing</Link>.
        </>
      )}
    </p>
  );
  // Caregivers should know what is recorded before they talk (CareMirror,
  // Shi et al. 2026, §7.2.1: not knowing makes people hold back). Everyone
  // else's saved conversations note mood too, and a long low run can lead to a
  // gentle support offer (backend/gmmar/caregiving.py, low mood). On a phone
  // the note is one line, "Mood may be noted · Turn off": two lines there
  // pushed the greeting's answers below the screen.
  const moodLine = (moodNote === "care" || moodNote === "general") && settings.data?.mood_tracking_enabled && (
    <p className="journal-note">
      <span className="wide-only">
        Mood may be noted to offer support. <Link className="tap-target" href={MOOD_SETTING_HREF}>Turn this off in Wellbeing</Link>.
      </span>
      <span className="phone-only">
        Mood may be noted ·{" "}
        <Link className="tap-target" href={MOOD_SETTING_HREF} aria-label="Turn off mood noting in Wellbeing">
          Turn off
        </Link>
      </span>
    </p>
  );

  // What both kinds of conversation share, in the same words in both lists:
  // a saved conversation's list left these out, as if only private sessions
  // went to the AI provider.
  const sharedFacts = (
    <>
      <li>
        <strong>Safety checks still run.</strong> If a message raises a concern, a short record is kept with your
        account: the type and level of concern and the time, not your words.
      </li>
      <li>
        <strong>Sent to our AI provider.</strong> To reply, your messages go to the AI service we use, which handles
        them under its own data policies.
      </li>
      <li>
        <strong>Server logs</strong> note when requests were made, not what you wrote.
      </li>
    </>
  );

  /** A saved conversation's list. ``withMood``: the mood line, when it is not already shown above the list. */
  const savedFacts = (withMood: boolean) => (
    <ul>
      <li>
        <strong>Kept in your history</strong> until you delete it.
        {guestDays !== undefined &&
          ` You are using the app without signing in, so it may be deleted if the app is not used here for ${guestDays} days.`}
      </li>
      {settings.data &&
        (settings.data.memory_enabled ? (
          <li>
            <strong>Memories only with your OK.</strong> I ask before saving anything about you, unless you ask me to
            remember it.
          </li>
        ) : (
          <li>
            <strong>Memory is off.</strong> I won’t use or save new memories.
          </li>
        ))}
      {withMood && moodNote !== "journal" && settings.data?.mood_tracking_enabled && (
        <li>
          <strong>Mood may be noted</strong> to offer support. <Link className="tap-target" href={MOOD_SETTING_HREF}>Turn this off in Wellbeing</Link>.
        </li>
      )}
      {sharedFacts}
    </ul>
  );

  // Every fact kept (this is a privacy promise), each point led by a few
  // bold words so the list can be scanned.
  const privateFacts = (
    <ul>
      <li>
        <strong>Deleted when you leave.</strong> Your messages and the replies are kept on our server only while you
        talk. They are permanently deleted when you end or leave the session, or {hoursText(hours)} after your last
        message if you just close the window.
      </li>
      <li>
        <strong>Not remembered.</strong> Nothing here is used for memories, summaries or later conversations, and your
        mood is not noted. Your saved memories aren’t used here either; your assistant’s name and style are.
      </li>
      {sharedFacts}
    </ul>
  );

  const endControls =
    onEnd &&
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
      // On the banner's first row, small and quiet like "End game": leaving
      // deletes the session anyway, and a full-size button on a row of its own
      // made the banner twice as tall and outweighed what the banner says.
      <button className="btn btn-quiet btn-quiet-danger banner-end" onClick={() => setConfirming(true)}>
        End session
      </button>
    ));

  // One layout for every banner, saved or private, before or after the first
  // message: the label and a short line on the left, "What is kept?" on the
  // right, and the whole row opens the list (a short scrolling box). They
  // differed in where "What is kept?" sat and how it looked. A private one
  // keeps its tint and edge, and its End button at the end of the row.
  const isPrivate = mode !== "saved";
  const folded = compact || open;
  const detail = isPrivate
    ? compact
      ? ": deleted when you leave it"
      : ": not added to your history, and deleted when you leave it"
    : compact
      ? ": in your history"
      : // Before the first message nothing is kept yet, so it says when it will be.
        ": added to your history once you send a message";
  return (
    <div
      className={`privacy-banner${isPrivate ? " private" : ""}${onEnd ? " has-end" : ""}`}
      role="note"
      aria-label={isPrivate ? "Private session" : undefined}
    >
      <details onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>
          <span>
            <strong>{isPrivate ? "Private session" : "Saved conversation"}</strong>
            {/* Hidden on a phone (styles/layout.css), where the row must stay one line. */}
            <span className="banner-detail">{detail}</span>
          </span>
          <span className="banner-more">
            What is kept?
            <MenuIcon name="chevron" className="toggle-chevron" />
          </span>
        </summary>
        {/* The list scrolls in its own box under the row, which stays put. The
            whole banner used to scroll, with the row pinned on top: the list
            slid under it and showed through as a cut-off line. After the first
            message, and whenever the list is open, the notes are in it: shown
            under an open list they came after the whole list, apart from it. */}
        <div className="banner-facts">
          {folded && journalNote}
          {isPrivate ? privateFacts : savedFacts(folded)}
        </div>
      </details>
      {/* Before the first message, what is recorded is in view (CareMirror, Shi
          et al. 2026, §7.2.1: not knowing makes people hold back). */}
      {!folded && (
        <>
          {journalNote}
          {moodLine}
        </>
      )}
      {endControls}
    </div>
  );
}
