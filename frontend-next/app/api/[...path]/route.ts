import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { backendFetch, bearer } from "@/lib/server/backend";
import { SESSION_COOKIE } from "@/lib/server/session";

// Only these backend paths are reachable from the browser.
const ALLOWED = [
  /^conversations(\/.*)?$/,
  /^chat(\/stream)?$/,
  /^users\/me(\/.*)?$/,
  /^(persona|user-profile|accessibility)\/schema$/,
  /^avatars\/catalog$/,
  /^games(\/.*)?$/,
  /^game-sessions\/.+$/,
  /^speech\/transcribe$/,
  /^community\/(groups|articles)$/,
  /^messages\/[0-9a-f-]{36}\/feedback$/,
  /^auth\/(me|config|logout|login\/start|welcome-event)$/,
];

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const path = (await ctx.params).path.join("/");
  if (!ALLOWED.some((rule) => rule.test(path))) {
    return NextResponse.json({ detail: "Not found." }, { status: 404 });
  }
  // CSRF guard: state-changing calls must come from our own client code.
  if (req.method !== "GET" && req.headers.get("x-pb-client") !== "1") {
    return NextResponse.json({ detail: "Forbidden." }, { status: 403 });
  }
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  const headers: Record<string, string> = { ...bearer(token) };
  const contentType = req.headers.get("content-type");
  if (contentType) headers["content-type"] = contentType; // keeps multipart boundary for voice
  // A problem report keeps the browser it came from (backend/feedback); nothing else needs it.
  const userAgent = req.headers.get("user-agent");
  if (path === "users/me/feedback" && userAgent) headers["user-agent"] = userAgent;
  // Games count a sticker day from the player's own midnight (games/core/collection.py).
  const zone = req.headers.get("x-time-zone");
  if (/^game(s|-sessions)\//.test(path) && zone && zone.length <= 64) headers["x-time-zone"] = zone;
  const hasBody = !["GET", "HEAD"].includes(req.method);
  let upstream: Response;
  try {
    upstream = await backendFetch(
      `/${path}${req.nextUrl.search}`,
      { method: req.method, headers, ...(hasBody ? { body: req.body, duplex: "half" as const } : {}) },
      req,
    );
  } catch (err) {
    // Backend down or too slow: log it here, give the client JSON it can read.
    console.error(`Backend request failed: ${req.method} /${path}`, err);
    return NextResponse.json(
      { detail: "The server could not be reached. Please try again in a moment." },
      { status: 502 },
    );
  }
  const responseHeaders: Record<string, string> = {
    "content-type": upstream.headers.get("content-type") ?? "application/json",
  };
  const retryAfter = upstream.headers.get("retry-after");
  if (retryAfter) responseHeaders["retry-after"] = retryAfter;
  // Streamed replies: "no-transform" also stops compression from buffering them.
  const cacheControl = upstream.headers.get("cache-control");
  if (cacheControl) responseHeaders["cache-control"] = cacheControl;
  const res = new NextResponse(upstream.status === 204 ? null : upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
  if (path === "auth/logout" && upstream.ok) res.cookies.delete(SESSION_COOKIE);
  return res;
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
