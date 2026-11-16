import type { ReactNode } from "react";

/**
 * "Loading your mood…" and the like: the words with the turning ring of the
 * startup card (AppLoading) and of links that are opening, so every wait in
 * the app looks the same and shows that something is happening. The ring
 * stands still where reduced motion is asked for (layout.css .link-spinner).
 * ``className``: "empty" for a page's centred message, "sidebar-note" in the list.
 */
export function LoadingLine({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <p className={className ? `${className} loading-line` : "loading-line"} role="status">
      <span className="link-spinner" aria-hidden="true" />
      {children}
    </p>
  );
}
