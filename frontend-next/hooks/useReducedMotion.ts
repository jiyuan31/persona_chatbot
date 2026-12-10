"use client";

import { useEffect, useState } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

/** "smooth", or "auto" (a jump) when the device asks for less motion. */
export function scrollBehavior(): ScrollBehavior {
  return window.matchMedia?.(QUERY).matches ? "auto" : "smooth";
}

/** Whether the device asks for less motion; follows the setting if it changes. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const list = window.matchMedia?.(QUERY);
    if (!list) return;
    setReduced(list.matches);
    const onChange = () => setReduced(list.matches);
    list.addEventListener("change", onChange);
    return () => list.removeEventListener("change", onChange);
  }, []);
  return reduced;
}
