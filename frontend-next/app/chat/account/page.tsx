"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { useSignInFlow } from "@/hooks/useSignInFlow";
import { api } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import { SIGN_IN_NOT_STARTED, startSignIn } from "@/lib/signIn";
import { BackLink } from "@/components/BackLink";
import { MenuIcon } from "@/components/MenuIcons";
import { ReportProblem } from "@/components/ReportProblem";

/** Optional account sign-in. Guests can keep using the app without it. */
export default function AccountPage() {
  const qc = useQueryClient();
  const me = useQuery(pageQueries.me);
  const config = useQuery(pageQueries.authConfig);
  const [notice, setNotice] = useState<{ text: string; error?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const { flow, cancel } = useSignInFlow(({ text, error }) => {
    setNotice({ text, error });
    setAnnouncement(text);
  });

  useEffect(() => heading.current?.focus(), []);

  const signIn = async () => {
    setNotice(null);
    setBusy(true);
    try {
      // Reached from the note after a first save (components/AccountHint)?
      const fromHint = new URLSearchParams(window.location.search).get("from") === "hint";
      await startSignIn("/chat/account", fromHint ? "hint" : "account");
    } catch {
      setNotice({ text: SIGN_IN_NOT_STARTED, error: true });
      setBusy(false);
    }
  };

  const signOut = async () => {
    setBusy(true);
    try {
      await api.logout();
    } catch {
      setBusy(false);
      setNotice({ text: "We could not sign you out. Please try again.", error: true });
      return;
    }
    qc.clear();
    // A fresh guest session starts on the next page.
    window.location.assign("/chat");
  };

  const user = me.data?.user;
  const loginEnabled = config.data?.account_login_enabled;
  const provider = config.data?.account_login_provider;
  const signInLabel = provider ? `Sign in with ${provider}` : "Sign in";

  return (
    <>
      <header className="panel-header">
        <BackLink toSettings />
        <h2 ref={heading} tabIndex={-1}>
          Account
        </h2>
      </header>

      {notice && (
        <p className={notice.error ? "notice error" : "notice"} role={notice.error ? "alert" : "status"}>
          {notice.text}
        </p>
      )}

      <div className="messages account">
        {(me.isPending || config.isPending) && <p className="empty">Loading…</p>}
        {(me.isError || config.isError) && (
          <div className="empty" role="alert">
            <p>We could not load your account details. <ReportProblem area="account" /></p>
            <button
              className="btn btn-primary"
              onClick={() => {
                me.refetch();
                config.refetch();
              }}
            >
              Try again
            </button>
          </div>
        )}

        {user?.account_type === "account" && (
          <section className="account-card" aria-labelledby="account-title">
            <h3 id="account-title">You are signed in{user.display_name ? ` as ${user.display_name}` : ""}</h3>
            <p>Your conversations, memories and settings are saved to your account.</p>
            <button className="btn btn-primary btn-with-icon" disabled={busy} onClick={signOut}>
              <MenuIcon name="signout" />
              {busy ? "Signing out…" : "Sign out"}
            </button>
            <p className="hint">After signing out you start a new guest session. Sign in again to get back to your data.</p>
          </section>
        )}

        {user?.account_type === "guest" && config.data && (
          <section className="account-card" aria-labelledby="account-title">
            <h3 id="account-title">You are using a guest session</h3>
            <p>
              You can keep chatting as a guest. Guest data is tied to this browser and may be deleted once it has
              not been used for {config.data.guest_data_retention_days} days.
            </p>

            {!loginEnabled ? (
              <p>Account sign-in is not set up on this server.</p>
            ) : flow ? (
              <div role="status">
                <p>Finishing sign-in… This page updates by itself.</p>
                <p>
                  Left the sign-in page before the end? <a href={flow.url}>Continue signing in</a>
                </p>
                <button className="btn" onClick={cancel}>
                  Cancel sign-in
                </button>
              </div>
            ) : (
              <>
                <p>
                  Sign in to keep your conversations and memories in an account. What you did as a guest moves to that
                  account. If the account already has a persona, picture, accessibility or memory settings, those are
                  kept.
                </p>
                <p>Nothing moves until sign-in succeeds.</p>
                <button className="btn btn-primary" disabled={busy} onClick={signIn}>
                  {busy ? "Starting…" : signInLabel}
                </button>
              </>
            )}
          </section>
        )}
      </div>

      <LiveAnnouncer message={announcement} />
    </>
  );
}
