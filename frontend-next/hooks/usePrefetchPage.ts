"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { prefetchPage } from "@/lib/pageQueries";

/**
 * Props for a link that starts loading its page's data as soon as the user
 * points at it, focuses it (keyboard) or touches it, so the page usually has
 * its data by the time it opens.
 */
export function usePrefetchPage() {
  const qc = useQueryClient();
  return useCallback(
    (href: string) => {
      const prefetch = () => prefetchPage(qc, href);
      return { onMouseEnter: prefetch, onFocus: prefetch, onTouchStart: prefetch };
    },
    [qc],
  );
}
