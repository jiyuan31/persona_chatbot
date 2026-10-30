import type { JournalEntry } from "./types";

/** Lowercase with runs of spaces collapsed, as the backend compares conversation text. */
function normalize(text: string): string {
  return text.split(/\s+/).filter(Boolean).join(" ").toLowerCase();
}

/**
 * Saved summaries whose title or summary contains ``search`` (ignoring case),
 * in the order given. The kept transcript is not searched: like the
 * conversation search, the assistant's wording would match almost any word.
 */
export function matchingSummaries(entries: JournalEntry[], search: string): JournalEntry[] {
  const wanted = normalize(search);
  if (!wanted) return entries;
  return entries.filter((e) => normalize(`${e.title ?? ""}\n${e.summary ?? ""}`).includes(wanted));
}

/** Read out after a search: "1 conversation found.", "3 saved summaries found." */
export function foundMessage(count: number, one: string, many: string): string {
  return count === 0 ? "Nothing found." : `${count} ${count === 1 ? one : many} found.`;
}
