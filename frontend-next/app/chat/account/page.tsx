"use client";

import { LoadingLine } from "@/components/LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { useSignInFlow } from "@/hooks/useSignInFlow";
import { pageQueries } from "@/lib/pageQueries";
import { SIGN_IN_NOT_STARTED, startSignIn } from "@/lib/signIn";
import { signOutOfDevice, SWITCH_ACCOUNT_PATH } from "@/lib/signOut";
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
  // Which signed-in action is under way: "out" (Sign out) or "switch".
  const [leaving, setLeaving] = useState<"out" | "switch" | null>(null);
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

  // Sign out: a fresh guest session starts on the next page, which (setup not
  // done yet) is the Welcome screen: sign in, or start as a guest. Switching
  // goes on from there to the provider's account picker (app/setup).
  const signOut = async (action: "out" | "switch") => {
    setNotice(null);
    setLeaving(action);
    try {
      await signOutOfDevice();
    } catch {
      setLeaving(null);
      setNotice({ text: "We could not sign you out. Please try again.", error: true });
      return;
    }
    qc.clear();
    window.location.assign(action === "switch" ? SWITCH_ACCOUNT_PATH : "/chat");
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
        {(me.isPending || config.isPending) && <LoadingLine className="empty">Loading…</LoadingLine>}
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
          <section className="memory-group memory-group-keep account-card" aria-labelledby="account-title">
            <div className="memory-group-title settings-box-head">
              <span className="memory-group-icon" aria-hidden="true">
                <MenuIcon name="account" />
              </span>
              <div>
                <h3 id="account-title">
                  You are signed in{user.display_name ? ` as ${user.display_name}` : ""}
                  {provider ? ` with ${provider}` : ""}
                </h3>
                <p className="memory-group-sub">Sign out, or switch to another account.</p>
              </div>
            </div>
            <p>
              Your conversations, memories and reminders are saved in your account. Sign in on another phone, tablet or
              computer to see them there too.
            </p>

            <div className="account-options">
              <div className="account-option">
                <button className="btn btn-primary btn-with-icon" disabled={leaving !== null} onClick={() => signOut("out")}>
                  <MenuIcon name="signout" />
                  {leaving === "out" ? "Signing out…" : "Sign out"}
                </button>
                <p className="hint">
                  When you are finished, or someone else will use this device. Nothing is deleted: sign in again to get
                  everything back.
                </p>
              </div>
              <div className="account-option">
                <button className="btn btn-with-icon" disabled={leaving !== null} onClick={() => signOut("switch")}>
                  <MenuIcon name="switch" />
                  {leaving === "switch" ? "Switching…" : "Switch account"}
                </button>
                <p className="hint">Signs you out, then lets you choose another {provider ? `${provider} ` : ""}account.</p>
              </div>
            </div>

            <aside className="account-note" aria-labelledby="account-note-title">
              <h4 id="account-note-title">Good to know</h4>
              <ul>
                <li>
                  After you sign out, reminder notifications stop on this device. To get them again, sign in and turn
                  them on in Reminders.
                </li>
                <li>
                  On a shared computer, also sign out of {provider ?? "the account you signed in with"} in this browser,
                  so the next person does not see your account.
                </li>
              </ul>
            </aside>
          </section>
        )}

        {user?.account_type === "guest" && config.data && (
          <section className="memory-group memory-group-keep account-card" aria-labelledby="account-title">
            <div className="memory-group-title settings-box-head">
              <span className="memory-group-icon" aria-hidden="true">
                <MenuIcon name="account" />
              </span>
              <div>
                <h3 id="account-title">You are not signed in</h3>
                <p className="memory-group-sub">Sign in to keep your conversations on all your devices.</p>
              </div>
            </div>
            <p>
              You can use the app without signing in. Without an account, you can only see what you save in this
              browser, and it may be deleted if the app is not used here for {config.data.guest_data_retention_days}{" "}
              days.
            </p>

            {!loginEnabled ? (
              <p>Signing in is not available on this server.</p>
            ) : flow ? (
              <div role="status">
                <p>Finishing sign-in… Please wait. This page updates by itself.</p>
                <p>
                  Closed the sign-in page too early? <a href={flow.url}>Continue signing in</a>
                </p>
                <button className="btn" onClick={cancel}>
                  Cancel sign-in
                </button>
              </div>
            ) : (
              <>
                <h4 className="account-subhead">Why sign in?</h4>
                <p>
                  Your conversations, memories and reminders are kept safe in your account, and you can see them on any
                  phone, tablet or computer where you sign in.
                </p>
                <h4 className="account-subhead">How it works</h4>
                <ol className="account-list">
                  <li>Tap “{signInLabel}” below.</li>
                  <li>
                    {provider ? `${provider}’s sign-in page` : "The sign-in page"} opens. Choose your account, or enter
                    your email and password there. This app never sees your password.
                  </li>
                  <li>You come back here, signed in. Anything you did before signing in is added to your account.</li>
                </ol>
                <p className="hint">
                  Used this account before? Its settings, such as your assistant, picture and text size, stay as they
                  were.
                </p>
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
