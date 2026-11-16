"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { pageQueries } from "@/lib/pageQueries";

/** The user's saved accessibility preferences (backend defaults when none are saved). */
export function useAccessibilityValues(enabled = true) {
  return useQuery({ ...pageQueries.accessibility, enabled });
}

/**
 * Shows a text size and contrast on the whole app (data attributes on <html>).
 * Text and voice also calls it to preview answers before they are saved.
 */
export function applyReading(values: { font_size?: unknown; high_contrast?: unknown }) {
  const root = document.documentElement;
  const size = values.font_size;
  if (size === "normal" || size === "large" || size === "extra_large") {
    root.dataset.fontSize = size;
  }
  root.dataset.contrast = values.high_contrast === false ? "standard" : "high";
}

/** Reads the user's saved preferences and applies them as data attributes on <html>. */
export function useApplyAccessibility(enabled: boolean) {
  const { data } = useAccessibilityValues(enabled);
  useEffect(() => {
    if (!data) return; // keep the safe defaults (large text, high contrast)
    applyReading(data);
  }, [data]);
}
