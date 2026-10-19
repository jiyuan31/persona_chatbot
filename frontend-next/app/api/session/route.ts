import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { backendFetch, bearer } from "@/lib/server/backend";
import { SESSION_COOKIE, setSessionCookie } from "@/lib/server/session";

/** Validate the cookie token, or start a guest session (like Chainlit does). */
export async function POST(req: NextRequest) {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (token) {
    const me = await backendFetch("/auth/me", { headers: bearer(token) }, req);
    if (me.ok) return NextResponse.json({ ...(await me.json()), replaced: false });
    if (me.status !== 401) {
      return NextResponse.json({ detail: "Session check failed." }, { status: 502 });
    }
  }
  const guest = await backendFetch("/auth/guest", { method: "POST" }, req);
  if (!guest.ok) {
    return NextResponse.json({ detail: "Could not start a session." }, { status: guest.status });
  }
  const data = await guest.json();
  const res = NextResponse.json({ user: data.user, replaced: Boolean(token) });
  setSessionCookie(res, data.access_token, data.expires_in);
  return res;
}
