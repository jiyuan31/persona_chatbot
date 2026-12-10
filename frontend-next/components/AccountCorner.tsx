"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { useSignOut } from "@/hooks/useSignOut";
import { pageQueries } from "@/lib/pageQueries";
import { canSignIn } from "@/lib/signIn";
import { MenuIcon } from "./MenuIcons";

/**
 * At the foot of the main menu, apart from the features: who is signed in,
 * and one tap to sign out or switch (a shared tablet), or for a guest to sign
 * in. Sign out and switch ask first: easy to tap by mistake. Not on a phone,
 * where the bottom bar has no room; there it stays under Settings › Account.
 */
export function AccountCorner() {
  const me = useQuery(pageQueries.me);
  const config = useQuery(pageQueries.authConfig);
  const user = me.data?.user;
  const withPassword = Boolean(user?.username);
  const { leaving, failed, signOut } = useSignOut({ withPassword });
  const [asking, setAsking] = useState<"out" | "switch" | null>(null);

  if (!user || !config.data) return null;
  const isGuest = user.account_type === "guest";
  // Nowhere to sign in to: nothing to show a guest.
  if (isGuest && !canSignIn(config.data)) return null;
  const name = isGuest ? "Guest" : user.display_name || user.username || "Your account";

  return (
    <section className="account-corner" aria-label="Your account">
      <div className="account-corner-who">
        <MenuIcon name="account" />
        <span className="account-corner-name">{name}</span>
      </div>
      {isGuest ? (
        <>
          <p className="account-corner-note">Sign in to keep your conversations on all your devices.</p>
          <Link className="btn btn-primary account-corner-btn" href="/chat/account">
            Sign in
          </Link>
        </>
      ) : asking ? (
        <div className="account-corner-confirm" role="group" aria-label={asking === "out" ? "Sign out?" : "Switch account?"}>
          <p>
            {asking === "out"
              ? "Sign out of this device? Nothing is deleted."
              : "Sign out and choose another account?"}
          </p>
          <div className="account-corner-actions">
            <button
              type="button"
              className="btn btn-primary account-corner-btn"
              disabled={leaving !== null}
              onClick={() => signOut(asking)}
            >
              {leaving ? (asking === "out" ? "Signing out…" : "Switching…") : asking === "out" ? "Sign out" : "Switch"}
            </button>
            <button
              type="button"
              className="btn account-corner-btn"
              disabled={leaving !== null}
              onClick={() => setAsking(null)}
              autoFocus
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <div className="account-corner-actions">
          <button type="button" className="btn account-corner-btn" onClick={() => setAsking("switch")}>
            Switch
          </button>
          <button type="button" className="btn account-corner-btn" onClick={() => setAsking("out")}>
            Sign out
          </button>
        </div>
      )}
      {failed && (
        <p className="field-error" role="alert">
          We could not sign you out. Please try again.
        </p>
      )}
    </section>
  );
}
