import type { NextRequest } from "next/server";

export const BACKEND = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

/**
 * Call FastAPI from the server. Forwards the client IP so the backend's
 * per-IP rate limits apply per user instead of to the Next.js server
 * (run uvicorn with --proxy-headers).
 */
export function backendFetch(
  path: string,
  init: RequestInit & { duplex?: "half" } = {},
  req?: NextRequest,
) {
  const headers = new Headers(init.headers);
  const xff = req?.headers.get("x-forwarded-for");
  if (xff) headers.set("x-forwarded-for", xff);
  return fetch(`${BACKEND}${path}`, {
    ...init,
    headers,
    cache: "no-store",
    signal: init.signal ?? AbortSignal.timeout(90_000),
  });
}

export const bearer = (token?: string): Record<string, string> =>
  token ? { authorization: `Bearer ${token}` } : {};
