import type { NextRequest } from "next/server";
import { passwordAuth } from "@/lib/server/passwordAuth";

/** Log in with a username and password (lib/server/passwordAuth.ts). */
export function POST(req: NextRequest) {
  return passwordAuth(req, "/auth/password-login");
}
