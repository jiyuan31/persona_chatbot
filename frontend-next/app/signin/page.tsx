"use client";

import { useEffect } from "react";
import { readFlow } from "@/lib/signIn";

/**
 * Where app/auth/oidc/callback sends the browser after the provider: on to the
 * page the sign-in started from (Account, or the welcome before setup), which
 * finishes it. Only this tab knows that page (sessionStorage).
 */
export default function SignInReturnPage() {
  useEffect(() => {
    const target = readFlow()?.returnTo ?? "/chat/account";
    window.location.replace(`${target}${window.location.search}`);
  }, []);

  return <p className="page">Finishing sign-in…</p>;
}
