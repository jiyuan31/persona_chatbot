import type { NextResponse } from "next/server";

export const SESSION_COOKIE = "pb_session";

/** The backend bearer token lives in an HttpOnly cookie; JS never sees it. */
export function setSessionCookie(res: NextResponse, token: string, maxAge: number) {
  res.cookies.set(SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
    maxAge,
    secure: process.env.SESSION_COOKIE_SECURE === "true",
  });
}
