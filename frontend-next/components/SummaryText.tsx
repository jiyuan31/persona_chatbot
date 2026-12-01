import { summaryParts } from "@/lib/summaryQuotes";

/** A summary with the user's own quoted words shown apart from the assistant's (lib/summaryQuotes.ts). */
export function SummaryText({ text }: { text: string }) {
  return (
    <>
      {summaryParts(text).map((part, i) =>
        part.own ? (
          <span key={i} className="user-words">
            <span className="sr-only">your words: </span>
            {part.text}
          </span>
        ) : (
          <span key={i}>{part.text}</span>
        ),
      )}
    </>
  );
}
