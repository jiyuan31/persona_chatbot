import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { backendFetch, bearer } from "@/lib/server/backend";
import { SESSION_COOKIE, setSessionCookie } from "@/lib/server/session";

/**
 * Register or log in with a username and password. The browser's guest
 * session goes along (register turns that guest into the account; log in
 * moves what it did into the account), and the account token that comes
 * back is put in the cookie here: it never reaches the browser.
 */
export async function passwordAuth(req: NextRequest, backendPath: "/auth/register" | "/auth/password-login") {
  // CSRF guard, as in the proxy: only our own client code.
  if (req.headers.get("x-pb-client") !== "1") {
    return NextResponse.json({ detail: "Forbidden." }, { status: 403 });
  }
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  let upstream: Response;
  try {
    upstream = await backendFetch(
      backendPath,
      {
        method: "POST",
        headers: { ...bearer(token), "content-type": "application/json" },
        body: await req.text(),
      },
      req,
    );
  } catch (err) {
    console.error(`Backend request failed: POST ${backendPath}`, err);
    return NextResponse.json(
      { detail: "The server could not be reached. Please try again in a moment." },
      { status: 502 },
    );
  }
  const body = await upstream.json().catch(() => ({}));
  if (!upstream.ok) {
    const headers: Record<string, string> = {};
    const retryAfter = upstream.headers.get("retry-after");
    if (retryAfter) headers["retry-after"] = retryAfter;
    return NextResponse.json(body, { status: upstream.status, headers });
  }
  const res = NextResponse.json({ user: body.user });
  setSessionCookie(res, body.access_token, body.expires_in);
  return res;
}
