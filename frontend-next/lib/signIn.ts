import { api } from "./api";
import type { LoginPollStatus, SignInSource } from "./types";

export const POLL_MS = 2_000;
// The backend expires a sign-in after 10 minutes.
export const POLL_LIMIT_MS = 10 * 60_000;
// Survives the trip to the provider and back in this tab, a reload, or
// visiting another page, so a sign-in in progress is not lost.
const FLOW_KEY = "pendingLoginFlow";
const DEFAULT_RETURN = "/chat/account";

/** A sign-in in progress. `returnTo` is the page that finishes it (app/signin). */
export type SignInFlow = { id: string; url: string; startedAt: number; returnTo: string };

/** Only a path on this site: the flow is read back from storage. */
export function safeReturnPath(path: unknown): string {
  return typeof path === "string" && path.startsWith("/") && !path.startsWith("//") ? path : DEFAULT_RETURN;
}

export function readFlow(): SignInFlow | null {
  try {
    const flow = JSON.parse(sessionStorage.getItem(FLOW_KEY) ?? "null") as SignInFlow | null;
    if (!flow || Date.now() - flow.startedAt >= POLL_LIMIT_MS) return null;
    return { ...flow, returnTo: safeReturnPath(flow.returnTo) };
  } catch {
    return null;
  }
}

export function writeFlow(flow: SignInFlow | null) {
  try {
    if (flow) sessionStorage.setItem(FLOW_KEY, JSON.stringify(flow));
    else sessionStorage.removeItem(FLOW_KEY);
  } catch {
    /* polling still works while this page stays open */
  }
}

/**
 * Go to the provider in this tab: a second tab was left showing the backend's
 * page, and phones handle new tabs poorly. The provider sends the browser to
 * app/auth/oidc/callback, then app/signin sends it on to `returnTo`.
 */
export async function startSignIn(returnTo: string, source: SignInSource) {
  const started = await api.startLogin(source);
  writeFlow({
    id: started.flow_id,
    url: started.authorization_url,
    startedAt: Date.now(),
    returnTo: safeReturnPath(returnTo),
  });
  window.location.assign(started.authorization_url);
}

export const SIGN_IN_DONE = "Your account is connected and your guest data was saved.";
export const SIGN_IN_CANCELLED = "Sign-in was cancelled. You are still using your guest session.";
export const SIGN_IN_NOT_STARTED = "Account sign-in could not be started. You can keep using the guest session.";
export const SIGN_IN_FAILED: Partial<Record<LoginPollStatus, string>> = {
  expired: "Sign-in took too long. Your guest session is still available; you can try again.",
  failed: "Sign-in did not complete. Your guest session is still available; you can try again.",
  consumed: "That sign-in was already used. Please start again.",
  merge_failed:
    "You signed in, but your guest data could not be moved. You are still using your guest session; please try again.",
};
