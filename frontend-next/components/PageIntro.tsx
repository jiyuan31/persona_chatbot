/**
 * A page's opening line, above its boxes. One that fits on a line stays on
 * one; a longer one starts each sentence on a line of its own. The line wraps
 * at about 70 characters (44rem) for easy reading, and one sentence running
 * on after another ("...run by others," then the rest on the next line) left
 * the first line ending mid-thought. Split when it fitted anyway ("How
 * you've felt this month and last." / "Only you can see this."), it only
 * looked choppy and made the page taller.
 */
export function splitSentences(text: string): string[] {
  return text
    .split(/(?<=[.!?])\s+(?=[A-Z“"‘'])/)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** About what fits on one line of an intro (44rem at the usual text size). */
export const ONE_LINE = 70;

/** The intro's lines: the whole text when it fits on one, else its sentences. */
export function introLines(text: string): string[] {
  const whole = text.trim();
  return whole.length <= ONE_LINE ? [whole] : splitSentences(whole);
}

export function PageIntro({
  text,
  className,
}: {
  text: string;
  className?: string;
}) {
  return (
    <p className={className ? `page-intro ${className}` : "page-intro"}>
      {introLines(text).map((line, i) => (
        <span key={i} className="intro-line">
          {/* A space between, so a screen reader still reads one paragraph. */}
          {line}{" "}
        </span>
      ))}
    </p>
  );
}
