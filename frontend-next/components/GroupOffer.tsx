"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { dismissOffer, groupOfferText, isOfferDismissed } from "@/lib/groups";
import type { GroupOfferKind } from "@/lib/types";
import { MenuIcon } from "./MenuIcons";

/** "Find a group" under a reply: the user opens it or says "Not now". Never part of the reply text. */
export function GroupOffer({ messageId, kind }: { messageId: string; kind: GroupOfferKind }) {
  // Read after mounting: localStorage is not available while rendering on the server.
  const [dismissed, setDismissed] = useState(true);
  useEffect(() => setDismissed(isOfferDismissed(messageId)), [messageId]);
  if (dismissed) return null;

  return (
    <div className="group-offer" role="group" aria-label="Find a group">
      <p className="chat-card-lead">
        <MenuIcon name="groups" />
        <span>{groupOfferText(kind)}</span>
      </p>
      <div className="group-offer-actions">
        <Link className="btn btn-primary" href="/chat/groups">
          Show groups
        </Link>
        <button
          type="button"
          className="btn"
          onClick={() => {
            dismissOffer(messageId);
            setDismissed(true);
          }}
        >
          Not now
        </button>
      </div>
    </div>
  );
}
