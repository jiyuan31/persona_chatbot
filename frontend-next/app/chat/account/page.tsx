"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { api } from "@/lib/api";
import { keys } from "@/lib/queryKeys";
import type { LoginPollStatus } from "@/lib/types";

const POLL_MS = 2_000;
// The backend expires a sign-in after 10 minutes.
const POLL_LIMIT_MS = 10 * 60_000;
// Survives a reload or visiting another page, so a sign-in in progress is not lost.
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
  const me = useQuery({ queryKey: keys.me, queryFn: api.me });
  const config = useQuery({ queryKey: keys.authConfig, queryFn: api.authConfig, staleTime: Infinity });
  const [flow, setFlow] = useState<Flow | null>(null);
  const [notice, setNotice] = useState<{ text: string; error?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [tabBlocked, setTabBlocked] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);
  useEffect(() => setFlow(readFlow()), []);

  const finish = useCallback((next: Flow | null, text: string, error = false) => {
    writeFlow(next);
    setFlow(next);
    setNotice({ text, error });
    setAnnouncement(text);
  }, []);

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
    let timer = setTimeout(tick, POLL_MS);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [flow, finish, qc]);

  const signIn = async () => {
    setNotice(null);
    setBusy(true);
    // Open the tab inside the click handler so pop-up blockers allow it.
    const tab = window.open("", "_blank");
    try {
      const started = await api.startLogin();
      const next = { id: started.flow_id, url: started.authorization_url, startedAt: Date.now() };
      if (tab) {
        tab.opener = null; // the provider's page must not control this one
        tab.location.href = started.authorization_url;
      }
      writeFlow(next);
      setFlow(next);
      setTabBlocked(!tab);
      setAnnouncement(
        tab ? "Sign-in opened in a new tab." : "Your browser blocked the new tab. Use the link to open the sign-in page.",
      );
    } catch {
      tab?.close();
      setNotice({ text: "Account sign-in could not be started. You can keep using the guest session.", error: true });
    } finally {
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

  return (
    <>
      <header className="panel-header">
        <Link className="btn back-link" href="/chat">
          ← Conversations
        </Link>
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
            <button className="btn" disabled={busy} onClick={signOut}>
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
                <p>
                  {tabBlocked
                    ? "Your browser blocked the new tab. Open the sign-in page with the link below, finish signing in, then come back here."
                    : "Finish signing in in the new tab, then come back here."}{" "}
                  This page updates by itself.
                </p>
                <p>
                  {tabBlocked ? "" : "Tab did not open? "}
                  <a href={flow.url} target="_blank" rel="noopener noreferrer">
                    Open the sign-in page
                  </a>
                </p>
                <button className="btn" onClick={cancel}>
                  Cancel sign-in
                </button>
              </div>
            ) : (
              <>
                <p>
                  If you choose <strong>Save guest data to an account</strong>, your conversations and memories will be
                  moved to that account. If the account already has a persona, picture, accessibility or memory
                  settings, those are kept.
                </p>
                <p>Nothing moves until sign-in succeeds.</p>
                <button className="btn btn-primary" disabled={busy} onClick={signIn}>
                  {busy ? "Starting…" : "Save guest data to an account"}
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
