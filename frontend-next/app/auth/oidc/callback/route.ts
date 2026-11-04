import { NextRequest, NextResponse } from "next/server";
import { backendFetch } from "@/lib/server/backend";

/**
 * The provider sends the browser back here (OIDC_REDIRECT_URI), on the app's
 * own address, so it works wherever the app is opened. The backend finishes
 * the sign-in; the browser goes back to the Account page in the same tab,
 * which completes it with the flow it kept in sessionStorage.
 */
export async function GET(req: NextRequest) {
  let ok = false;
  try {
    const res = await backendFetch(`/auth/oidc/callback${req.nextUrl.search}`, {}, req);
    ok = res.ok;
  } catch (err) {
    console.error("Sign-in callback could not reach the backend", err);
  }
  // Relative, so a tunnel or proxy in front of the app keeps its own address.
  const location = ok ? "/chat/account" : "/chat/account?signin=failed";
  return new NextResponse(null, { status: 303, headers: { location } });
}
