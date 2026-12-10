"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useAccessibilityValues } from "@/hooks/useAccessibility";
import { api } from "@/lib/api";
import { keys } from "@/lib/queryKeys";
import type { AccessibilityValues } from "@/lib/types";
import { LiveAnnouncer } from "./LiveAnnouncer";

/** The text sizes on Text and voice (backend/accessibility/definition.py font_size). */
export const TEXT_SIZES: { value: NonNullable<AccessibilityValues["font_size"]>; label: string }[] = [
  { value: "normal", label: "Normal" },
  { value: "large", label: "Large" },
  { value: "extra_large", label: "Extra large" },
];

/**
 * Text size at the top of the Settings page: one tap from opening Settings,
 * for someone who finds the text hard to read (as Senior Support's Settings
 * opens on its text size). Kept at once, no Save: the whole app shows the new
 * size straight away (useApplyAccessibility follows the cache), and another
 * tap undoes it. The same setting as on Text and voice.
 */
export function TextSizeQuick() {
  const qc = useQueryClient();
  const settings = useAccessibilityValues();
  const [announcement, setAnnouncement] = useState("");
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const current = settings.data?.font_size ?? "large";

  const choose = async (size: (typeof TEXT_SIZES)[number]["value"]) => {
    const before = settings.data;
    if (!before || size === current) return;
    setFailed(false);
    setSaving(true);
    // Shown at once; put back if it could not be kept.
    qc.setQueryData<AccessibilityValues>(keys.accessibility, { ...before, font_size: size });
    try {
      const result = await api.saveAccessibility({ ...before, font_size: size });
      qc.setQueryData(keys.accessibility, result.values);
      const label = TEXT_SIZES.find((s) => s.value === size)?.label ?? size;
      setAnnouncement(`Text size set to ${label}.`);
    } catch {
      qc.setQueryData(keys.accessibility, before);
      setFailed(true);
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="text-size-quick" aria-labelledby="text-size-quick-title">
      <h3 id="text-size-quick-title">Text size</h3>
      <div className="text-size-choices" role="group" aria-labelledby="text-size-quick-title">
        {TEXT_SIZES.map((size) => (
          <button
            key={size.value}
            type="button"
            className="btn"
            aria-pressed={current === size.value}
            disabled={!settings.data || saving}
            onClick={() => choose(size.value)}
          >
            {size.label}
          </button>
        ))}
      </div>
      <p className="hint">Changes straight away. Contrast and voice are under Text and voice.</p>
      {announcement && !failed && (
        <p className="text-size-saved" aria-hidden="true">
          {announcement}
        </p>
      )}
      {failed && (
        <p className="field-error" role="alert">
          We could not keep that size. Please try again.
        </p>
      )}
      <LiveAnnouncer message={announcement} />
    </section>
  );
}
