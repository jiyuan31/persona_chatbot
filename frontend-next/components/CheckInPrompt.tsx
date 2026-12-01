"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";
import { pageQueries } from "@/lib/pageQueries";
import { checkInSnoozed, checkInToOffer, lookOf, questionnaireMeta, snoozeCheckIn, WELLBEING_HREF } from "@/lib/wellbeing";

/**
 * A small card on the New conversation screen when a wellbeing check-in is
 * suggested: one tap to start it, or "Not now", which pauses the card until
 * that check-in would next be suggested (two weeks for Stress and mood).
 * Never shown inside a conversation, and never more than one card
 * (CareMirror, Shi et al. 2026, §7.3.1: brief, skippable, not another chore).
 */
export function CheckInPrompt() {
  const overview = useQuery(pageQueries.wellbeing);
  // Read after mounting: localStorage is not there while the page is drawn on the server.
  const [snoozed, setSnoozed] = useState(true);
  useEffect(() => setSnoozed(checkInSnoozed()), []);

  const offer = overview.data ? checkInToOffer(overview.data.questionnaires) : null;
  if (!offer || snoozed) return null;
  const look = lookOf(offer.id);

  return (
    <aside className={`check-in-prompt wellbeing-accent-${look.accent}`} aria-labelledby="check-in-prompt-title">
      <span className="check-in-prompt-emoji" aria-hidden="true">
        {look.emoji}
      </span>
      <div className="check-in-prompt-text">
        <p id="check-in-prompt-title" className="check-in-prompt-title">
          A quick check-in: {offer.title}
        </p>
        <p className="check-in-prompt-meta">{questionnaireMeta(offer)} · only you see the answers</p>
      </div>
      <div className="check-in-prompt-actions">
        <Link className="btn btn-primary" href={`${WELLBEING_HREF}?start=${offer.id}`}>
          Start
        </Link>
        <button
          type="button"
          className="btn"
          onClick={() => {
            snoozeCheckIn(offer);
            setSnoozed(true);
          }}
        >
          Not now
        </button>
      </div>
    </aside>
  );
}
