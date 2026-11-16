"use client";

import { useEffect, useState } from "react";
import { MenuIcon } from "./MenuIcons";

/** Long enough that a fast start goes straight to the page, without a flash of this. */
export const APP_LOADING_DELAY_MS = 500;

/**
 * While the app starts (app/chat/layout.tsx) or setup loads (app/setup):
 * a small centred card with the app's round icon and a turning ring, in the
 * same look as the welcome page. Shown only after a moment; its words are
 * then announced once to screen readers.
 */
export function AppLoading({ message = "Getting things ready…" }: { message?: string }) {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setShown(true), APP_LOADING_DELAY_MS);
    return () => clearTimeout(timer);
  }, []);

  return (
    <main className="app-loading" id="main" aria-busy="true">
      <div role="status">
        {shown && (
          <div className="app-loading-card">
            <span className="setup-title-icon" aria-hidden="true">
              <MenuIcon name="assistant" />
            </span>
            <p className="app-loading-text">
              {/* The links' ring; still where reduced motion is asked for (layout.css). */}
              <span className="link-spinner" aria-hidden="true" />
              {message}
            </p>
          </div>
        )}
      </div>
    </main>
  );
}
