"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "@/lib/api";
import { keys } from "@/lib/queryKeys";

/** The user's saved accessibility preferences (backend defaults when none are saved). */
export function useAccessibilityValues(enabled = true) {
  return useQuery({
    queryKey: keys.accessibility,
    queryFn: async () => (await api.accessibility()).values,
    enabled,
    staleTime: 5 * 60_000,
  });
}

/** Reads the user's saved preferences and applies them as data attributes on <html>. */
export function useApplyAccessibility(enabled: boolean) {
  const { data } = useAccessibilityValues(enabled);
  useEffect(() => {
    if (!data) return; // keep the safe defaults (large text, high contrast)
    const root = document.documentElement;
    const size = data.font_size;
    if (size === "normal" || size === "large" || size === "extra_large") {
      root.dataset.fontSize = size;
    }
    root.dataset.contrast = data.high_contrast === false ? "standard" : "high";
  }, [data]);
}
