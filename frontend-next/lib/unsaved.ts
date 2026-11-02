/** Whether a settings form's answers differ from the saved ones. A key only
    one side has counts as changed unless its value is empty. */
export function hasUnsavedChanges(values: Record<string, unknown>, saved: Record<string, unknown>): boolean {
  const keys = new Set([...Object.keys(values), ...Object.keys(saved)]);
  for (const key of keys) {
    if (comparable(values[key]) !== comparable(saved[key])) return true;
  }
  return false;
}

function comparable(value: unknown): string {
  if (value === undefined || value === null || value === "") return "";
  if (Array.isArray(value)) return JSON.stringify([...value].map(String).sort());
  return JSON.stringify(value);
}

type ClickLike = Pick<MouseEvent, "button" | "defaultPrevented" | "metaKey" | "ctrlKey" | "shiftKey" | "altKey">;

/** The in-app page a click on `anchor` would open, or null when the click
    should be left alone (new tab, another site, a download, this page). */
export function leavingHref(event: ClickLike, anchor: HTMLAnchorElement, current: Location): string | null {
  if (event.defaultPrevented || event.button !== 0) return null;
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return null;
  if (anchor.target && anchor.target !== "_self") return null;
  if (anchor.hasAttribute("download")) return null;
  const url = new URL(anchor.href, current.href);
  if (url.origin !== current.origin) return null;
  if (url.pathname === current.pathname && url.search === current.search) return null;
  return url.pathname + url.search + url.hash;
}
