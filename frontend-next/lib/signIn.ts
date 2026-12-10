import { api } from "./api";
import type { AuthConfig, LoginPollStatus, SignInSource } from "./types";

export const POLL_MS = 2_000;
// The backend expires a sign-in after 10 minutes.
export const POLL_LIMIT_MS = 10 * 60_000;
// Survives the trip to the provider and back in this tab, a reload, or
// visiting another page, so a sign-in in progress is not lost.
const FLOW_KEY = "pendingLoginFlow";
/** Set once a visitor chose "Start without signing in" on the Welcome screen
    (app/setup); cleared on sign-out, so the next visit offers sign-in again. */
export const WELCOME_ANSWERED_KEY = "pb.welcomeAnswered";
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

// Plain words: "not signed in", never "guest session" or "guest data".
const STILL_USABLE = "You can keep using the app without signing in.";
export const SIGN_IN_DONE = "You are signed in. Anything you did before signing in is now in your account.";
export const SIGN_IN_CANCELLED = `Sign-in was cancelled. ${STILL_USABLE}`;
export const SIGN_IN_NOT_STARTED = `Sign-in could not start. Please try again in a moment. ${STILL_USABLE}`;
export const SIGN_IN_FAILED: Partial<Record<LoginPollStatus, string>> = {
  expired: `Sign-in took too long, so it was stopped. Please try again. ${STILL_USABLE}`,
  failed: `Sign-in did not finish. Please try again. ${STILL_USABLE}`,
  consumed: "That sign-in link was already used. Please tap Sign in again.",
  merge_failed:
    "Sign-in did not finish: what you did before signing in could not be added to your account. Nothing was lost. Please try again.",
};

/**
 * Whether a guest has somewhere to sign in: a provider such as Google, or a
 * username and password, which the server always offers. Only the provider
 * was counted, so on a server without Google (Render) a guest saw no
 * "Sign in" at the foot of the menu, no hint and no "Guest" in Settings,
 * though the Account page offered a username and password all along.
 */
export function canSignIn(config: AuthConfig | undefined | null): boolean {
  return Boolean(config && (config.account_login_enabled || config.password_login_enabled));
}
