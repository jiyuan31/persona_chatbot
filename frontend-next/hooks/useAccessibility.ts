"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { pageQueries } from "@/lib/pageQueries";

/** The user's saved accessibility preferences (backend defaults when none are saved). */
export function useAccessibilityValues(enabled = true) {
  return useQuery({ ...pageQueries.accessibility, enabled });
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
