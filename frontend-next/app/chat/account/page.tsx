"use client";

import { LoadingLine } from "@/components/LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { useSignInFlow } from "@/hooks/useSignInFlow";
import { pageQueries } from "@/lib/pageQueries";
import { SIGN_IN_NOT_STARTED, startSignIn } from "@/lib/signIn";
import { useSignOut } from "@/hooks/useSignOut";
import { usePageRestore } from "@/hooks/usePageRestore";
import { BackLink } from "@/components/BackLink";
import { GoogleLogo } from "@/components/GoogleLogo";
import { MenuIcon } from "@/components/MenuIcons";
import { PasswordAuth } from "@/components/PasswordAuth";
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
  // Back from Google's page: the button was left on "Starting…".
  usePageRestore(() => setBusy(false));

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

  const user = me.data?.user;
  // Signed in with a username and password, not with Google.
  const withPassword = Boolean(user?.username);
  // Sign out or switch: the same as the menu's account corner (hooks/useSignOut.ts).
  const { leaving, failed: signOutFailed, signOut: leave } = useSignOut({ withPassword });
  const signOut = (action: "out" | "switch") => {
    setNotice(null);
    void leave(action);
  };
  useEffect(() => {
    if (signOutFailed) setNotice({ text: "We could not sign you out. Please try again.", error: true });
  }, [signOutFailed]);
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
                  {withPassword
                    ? `You are signed in as ${user.username}`
                    : `You are signed in${user.display_name ? ` as ${user.display_name}` : ""}${provider ? ` with ${provider}` : ""}`}
                </h3>
                {/* What being signed in means, rather than a line repeating
                    the two buttons below. */}
                <p className="memory-group-sub">Everything is saved in your account, on any device you sign in on.</p>
              </div>
            </div>

            {/* Two buttons side by side, no box around each: "Switch account"
                says what it does. The reassurance comes before either is
                pressed, and both sign out. */}
            <div className="account-options">
              <button className="btn btn-primary btn-with-icon" disabled={leaving !== null} onClick={() => signOut("out")}>
                <MenuIcon name="signout" />
                {leaving === "out" ? "Signing out…" : "Sign out"}
              </button>
              <button className="btn btn-with-icon" disabled={leaving !== null} onClick={() => signOut("switch")}>
                <MenuIcon name="switch" />
                {leaving === "switch" ? "Switching…" : "Switch account"}
              </button>
            </div>
            <p className="hint account-options-hint">Nothing is deleted. Sign in again to get everything back.</p>

            <aside className="account-note" aria-labelledby="account-note-title">
              <h4 id="account-note-title">Good to know</h4>
              <ul>
                <li>Reminder notifications stop on this device until you sign in again.</li>
                {!withPassword && (
                  <li>On a shared computer, also sign out of {provider ?? "the account you signed in with"}.</li>
                )}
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
                <p className="memory-group-sub">Create an account or sign in to keep your conversations on all your devices.</p>
              </div>
            </div>
            <p>
              Without an account, what you save stays in this browser only, and is deleted after{" "}
              {config.data.guest_data_retention_days} days unused.
            </p>

            <PasswordAuth
              headingLevel={4}
              onDone={async (kind) => {
                // Everything now belongs to the account: refetch it all.
                await qc.invalidateQueries();
                const text =
                  kind === "register"
                    ? "Your account is ready. Everything you did before is in it."
                    : "You are signed in. Anything you did before signing in is now in your account.";
                setNotice({ text });
                setAnnouncement(text);
              }}
            />

            {!loginEnabled ? null : flow ? (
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
                <h4 className="account-subhead">Or sign in with {provider ?? "another account"}</h4>
                <p className="hint">
                  Opens {provider ? `${provider}’s` : "the"} sign-in page. This app never sees your password, and what
                  you did before is added to your account.
                </p>
                <button className="btn btn-with-icon" disabled={busy} onClick={signIn}>
                  {provider === "Google" ? <GoogleLogo /> : <MenuIcon name="account" />}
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
