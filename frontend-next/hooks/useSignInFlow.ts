"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { usePageRestore } from "@/hooks/usePageRestore";
import { api } from "@/lib/api";
import {
  POLL_LIMIT_MS,
  POLL_MS,
  readFlow,
  SIGN_IN_CANCELLED,
  SIGN_IN_DONE,
  SIGN_IN_FAILED,
  type SignInFlow,
  writeFlow,
} from "@/lib/signIn";

export type SignInResult = { text: string; error: boolean; completed: boolean };

/**
 * Finishes a sign-in started with startSignIn, on the page it returns to:
 * polls the BFF, which merges the guest data and swaps the session cookie.
 * `onResult` hears how it ended.
 *
 * `ready`: wait until the page's own data has loaded. A query still loading
 * when the sign-in completes is not fetched again by the refresh below (it
 * joins the load already running, started as the guest), so the page showed
 * the guest's data after signing in (the Welcome screen, app/setup).
 */
export function useSignInFlow(onResult: (result: SignInResult) => void, { ready = true }: { ready?: boolean } = {}) {
  const qc = useQueryClient();
  const [flow, setFlow] = useState<SignInFlow | null>(null);
  const report = useRef(onResult);
  useEffect(() => {
    report.current = onResult;
  });

  const finish = useCallback((text: string, error = false, completed = false) => {
    writeFlow(null);
    setFlow(null);
    report.current({ text, error, completed });
  }, []);

  useEffect(() => {
    // Back from the provider: "signin=failed" when the backend could not
    // finish (app/auth/oidc/callback); otherwise polling completes it.
    const url = new URL(window.location.href);
    const failed = url.searchParams.get("signin") === "failed";
    if (failed) {
      url.searchParams.delete("signin");
      window.history.replaceState(null, "", url);
    }
    const pending = readFlow();
    // Back from the provider's page with the browser's Back button: the
    // person left without signing in, so nothing will finish. Waiting showed
    // "Finishing sign-in… Please wait" for up to ten minutes. The provider's
    // own return is a new page load ("navigate"), never "back_forward".
    const navigation = performance.getEntriesByType?.("navigation")[0] as PerformanceNavigationTiming | undefined;
    const cameBack = navigation?.type === "back_forward";
    if (failed && pending) finish(SIGN_IN_FAILED.failed!, true);
    else if (cameBack && pending) finish(SIGN_IN_CANCELLED);
    else setFlow(pending);
  }, [finish]);

  // The same, when the browser shows the page again from its back/forward
  // cache (no new load): the sign-in left in storage is cancelled too.
  usePageRestore(() => {
    if (readFlow()) finish(SIGN_IN_CANCELLED);
  });

  useEffect(() => {
    if (!flow || !ready) return;
    let stopped = false;
    const tick = async () => {
      if (stopped) return;
      if (Date.now() - flow.startedAt > POLL_LIMIT_MS) {
        finish(SIGN_IN_FAILED.expired!, true);
        return;
      }
      const { status } = await api.pollLogin(flow.id).catch(() => ({ status: "pending" as const }));
      if (stopped) return;
      if (status === "completed") {
        // Everything now belongs to the account: refetch it all.
        await qc.invalidateQueries();
        finish(SIGN_IN_DONE, false, true);
        return;
      }
      if (status in SIGN_IN_FAILED) {
        finish(SIGN_IN_FAILED[status]!, true);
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
  }, [flow, ready, finish, qc]);

  const cancel = useCallback(() => finish(SIGN_IN_CANCELLED), [finish]);
  return { flow, cancel };
}
