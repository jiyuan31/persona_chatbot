"use client";

import { useLinkStatus } from "next/link";
import type { ReactNode } from "react";

/** Goes inside a <Link>: shows `whilePending` from the click until the next
    page (or its loading.tsx) appears. Without it a slow page left the old
    screen up with no sign the click worked, and people clicked again. */
export function LinkPending({ children, whilePending }: { children: ReactNode; whilePending: ReactNode }) {
  const { pending } = useLinkStatus();
  return <>{pending ? whilePending : children}</>;
}

/** A spinner the size of a menu icon, for a link whose label should not move. */
export function LinkSpinner() {
  return <span className="btn-icon link-spinner" aria-hidden="true" />;
}
