"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { api } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import type { LoginPollStatus } from "@/lib/types";
import { BackLink } from "@/components/BackLink";
import { MenuIcon } from "@/components/MenuIcons";

const POLL_MS = 2_000;
// The backend expires a sign-in after 10 minutes.
const POLL_LIMIT_MS = 10 * 60_000;
// Survives the trip to the provider and back in this tab, a reload, or
// visiting another page, so a sign-in in progress is not lost.
const FLOW_KEY = "pendingLoginFlow";

type Flow = { id: string; url: string; startedAt: number };

function readFlow(): Flow | null {
  try {
    const flow = JSON.parse(sessionStorage.getItem(FLOW_KEY) ?? "null") as Flow | null;
    return flow && Date.now() - flow.startedAt < POLL_LIMIT_MS ? flow : null;
  } catch {
    return null;
  }
}

function writeFlow(flow: Flow | null) {
  try {
    if (flow) sessionStorage.setItem(FLOW_KEY, JSON.stringify(flow));
    else sessionStorage.removeItem(FLOW_KEY);
  } catch {
    /* polling still works while this page stays open */
  }
}

const FAILED: Partial<Record<LoginPollStatus, string>> = {
  expired: "Sign-in took too long. Your guest session is still available; you can try again.",
  failed: "Sign-in did not complete. Your guest session is still available; you can try again.",
  consumed: "That sign-in was already used. Please start again.",
  merge_failed:
    "You signed in, but your guest data could not be moved. You are still using your guest session; please try again.",
};

/** Optional account sign-in. Guests can keep using the app without it. */
export default function AccountPage() {
  const qc = useQueryClient();
  const me = useQuery(pageQueries.me);
  const config = useQuery(pageQueries.authConfig);
  const [flow, setFlow] = useState<Flow | null>(null);
  const [notice, setNotice] = useState<{ text: string; error?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  const finish = useCallback((next: Flow | null, text: string, error = false) => {
    writeFlow(next);
    setFlow(next);
    setNotice({ text, error });
    setAnnouncement(text);
  }, []);

  useEffect(() => heading.current?.focus(), []);
  useEffect(() => {
    // Back from the provider (app/auth/oidc/callback): "signin=failed" when
    // the backend could not finish; otherwise polling completes the sign-in.
    const url = new URL(window.location.href);
    const failed = url.searchParams.get("signin") === "failed";
    if (failed) {
      url.searchParams.delete("signin");
      window.history.replaceState(null, "", url);
    }
    const pending = readFlow();
    if (failed && pending) finish(null, FAILED.failed!, true);
    else setFlow(pending);
  }, [finish]);

  // Poll the BFF; on completion it merges the guest data and swaps the session cookie.
  useEffect(() => {
    if (!flow) return;
    let stopped = false;
    const tick = async () => {
      if (stopped) return;
      if (Date.now() - flow.startedAt > POLL_LIMIT_MS) {
        finish(null, FAILED.expired!, true);
        return;
      }
      const { status } = await api.pollLogin(flow.id).catch(() => ({ status: "pending" as const }));
      if (stopped) return;
      if (status === "completed") {
        finish(null, "Your account is connected and your guest data was saved.");
        // Everything now belongs to the account: refetch it all.
        await qc.invalidateQueries();
        return;
      }
      if (status in FAILED) {
        finish(null, FAILED[status]!, true);
        return;
      }
      timer = setTimeout(tick, POLL_MS);
    };
    // Right away: coming back from the provider, the sign-in is usually done.
    let timer = setTimeout(tick, 0);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [flow, finish, qc]);

  const signIn = async () => {
    setNotice(null);
    setBusy(true);
    try {
      const started = await api.startLogin();
      writeFlow({ id: started.flow_id, url: started.authorization_url, startedAt: Date.now() });
      // In this tab: a second tab was left showing the backend's page, and
      // phones handle new tabs poorly. The provider sends the browser back here.
      window.location.assign(started.authorization_url);
    } catch {
      setNotice({ text: "Account sign-in could not be started. You can keep using the guest session.", error: true });
      setBusy(false);
    }
  };

  const cancel = () => finish(null, "Sign-in was cancelled. You are still using your guest session.");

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
        <BackLink />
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
            <p>We could not load your account details.</p>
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
