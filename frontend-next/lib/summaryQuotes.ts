/**
 * Words in quotation marks in a summary are the user's own: the server keeps
 * quotation marks only around words the user actually wrote
 * (backend/journal/summary.py, mark_user_quotes), and a quote the user adds
 * while editing is theirs too. So the app can show them apart from what the
 * assistant wrote (CareMirror, Shi et al. 2026, §7.3.4).
 */

export type SummaryPart = { text: string; own: boolean };

const QUOTED = /[“"]([^“”"\n]+)[”"]/g;

/** The summary split into the user's quoted words (`own`, marks included) and the rest. */
export function summaryParts(summary: string): SummaryPart[] {
  const parts: SummaryPart[] = [];
  let last = 0;
  for (const match of summary.matchAll(QUOTED)) {
    const start = match.index ?? 0;
    if (!match[1].trim()) continue;
    if (start > last) parts.push({ text: summary.slice(last, start), own: false });
    parts.push({ text: match[0], own: true });
    last = start + match[0].length;
  }
  if (last < summary.length) parts.push({ text: summary.slice(last), own: false });
  return parts;
}

/** Just the user's quoted words, without the marks, in order. */
export function userQuotes(summary: string): string[] {
  return summaryParts(summary)
    .filter((p) => p.own)
    .map((p) => p.text.slice(1, -1).trim());
}
