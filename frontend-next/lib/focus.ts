/**
 * Where keyboard focus goes when the button that had it disappears: a row
 * deleted from a list, or a photo closed. Left alone, focus falls back to
 * the top of the page, and someone using the keyboard or a screen reader has
 * to find their way back down to where they were.
 */

/** The heading of the box (section) an element is in: "Your reminders". */
export function headingNear(el: Element | null): HTMLElement | null {
  return el?.closest("section")?.querySelector<HTMLElement>("h2, h3") ?? null;
}

/**
 * Focus the first of `targets` still on the page, once the page has drawn
 * the change. A heading is made focusable (from script only) for this.
 */
export function focusSoon(...targets: (HTMLElement | null | undefined)[]): void {
  requestAnimationFrame(() => {
    const target = targets.find((t) => t?.isConnected);
    if (!target) return;
    if (!target.hasAttribute("tabindex") && !target.matches("a[href], button, input, select, textarea")) {
      target.tabIndex = -1;
    }
    target.focus();
  });
}
