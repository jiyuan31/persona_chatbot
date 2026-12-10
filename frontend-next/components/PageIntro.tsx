/**
 * A page's opening line, above its boxes, with each sentence starting on a
 * line of its own. The line still wraps at about 70 characters (44rem) for
 * easy reading; one sentence running on after another (“...run by others,”
 * then the rest on the next line) left the first line ending mid-thought.
 */
export function splitSentences(text: string): string[] {
  return text
    .split(/(?<=[.!?])\s+(?=[A-Z“"‘'])/)
    .map((s) => s.trim())
    .filter(Boolean);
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
      {splitSentences(text).map((sentence, i) => (
        <span key={i} className="intro-line">
          {/* A space between, so a screen reader still reads one paragraph. */}
          {sentence}{" "}
        </span>
      ))}
    </p>
  );
}
