"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { claimAccountHint } from "@/lib/accountHint";
import { pageQueries } from "@/lib/pageQueries";

/**
 * Under the confirmation of a guest's first saved memory, reminder or
 * summary: what they just saved lives only in this browser. Shown once per
 * browser, and only when account sign-in is set up on the server.
 */
export function AccountHint({ when }: { when: boolean }) {
  const me = useQuery(pageQueries.me);
  const config = useQuery(pageQueries.authConfig);
  const [shown, setShown] = useState(false);
  const eligible =
    when && me.data?.user?.account_type === "guest" && config.data?.account_login_enabled === true;

  useEffect(() => {
    if (eligible && claimAccountHint()) setShown(true);
  }, [eligible]);

  // It appears below what was just saved, often under the visible part of the
  // conversation: bring it into view (as the saved-summary notice does).
  const box = useRef<HTMLElement>(null);
  useEffect(() => {
    if (shown) box.current?.scrollIntoView({ block: "nearest" });
  }, [shown]);

  if (!shown) return null;
  const days = config.data?.guest_data_retention_days;
  return (
    <aside className="account-hint" aria-label="Keep what you save" ref={box}>
      <p role="status">
        You are using the app as a guest, so this is kept only in this browser
        {days ? `, and deleted after ${days} days without use` : ""}. Sign in to keep it on all your devices.
      </p>
      <div className="actions">
        {/* "from=hint": a sign-in started there is counted as coming from this note. */}
        <Link className="btn btn-primary" href="/chat/account?from=hint">
          Sign in to keep it
        </Link>
        <button className="btn" onClick={() => setShown(false)}>
          Not now
        </button>
      </div>
    </aside>
  );
}
