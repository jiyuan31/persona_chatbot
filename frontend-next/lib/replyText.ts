/**
 * Replies often give each suggestion a bold heading on its own line:
 *
 *   **Shorter walks**
 *   You might reduce your walking time...
 *
 * Markdown joins the two lines with a space, which showed (and read aloud)
 * as "Shorter walks You might reduce...". A colon after the heading keeps
 * it a heading: "Shorter walks: You might reduce...". Left alone: a heading
 * that already ends in punctuation, and one followed by a blank line or by
 * a list, quote or heading, which start a block of their own, so nothing
 * runs on.
 */
export function labelBoldHeadings(markdown: string): string {
  return markdown.replace(
    /^([ \t]*)(\*\*|__)([^*_\n]*[^*_\n\s.:;!?,。：！？])\2([ \t]*\n)(?=[ \t]*(?![-*+>#]|\d+[.)])\S)/gm,
    "$1$2$3:$2$4",
  );
}
