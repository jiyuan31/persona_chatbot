"use client";

import { useEffect, useRef } from "react";

/**
 * Runs ``onRestore`` when the browser shows this page again from its
 * back/forward cache: Back from Google's sign-in page brings the page back as
 * it was left, with "Starting…" still on a disabled button and nothing to
 * reset it (no reload, no remount).
 */
export function usePageRestore(onRestore: () => void) {
  const latest = useRef(onRestore);
  latest.current = onRestore;
  useEffect(() => {
    const onShow = (event: PageTransitionEvent) => {
      if (event.persisted) latest.current();
    };
    window.addEventListener("pageshow", onShow);
    return () => window.removeEventListener("pageshow", onShow);
  }, []);
}
