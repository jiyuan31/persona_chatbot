"use client";

import { describeSources, formatReviewed } from "@/lib/grounding";
import type { MessageMetadata } from "@/lib/types";

/** Sources and limits under an assistant reply. Icons are decorative; the words carry the meaning. */
export function SourceNote({
  metadata,
  shownBefore,
}: {
  metadata: MessageMetadata | undefined;
  /** Notes earlier replies showed in full: shown short here. */
  shownBefore?: ReadonlySet<string>;
}) {
  const note = describeSources(metadata, shownBefore);
  if (!note) return null;
  const icon = note.status === "sourced" || note.status === "partial" ? "✓" : "ⓘ";

  return (
    <div className={`source-note${note.status ? ` ${note.status}` : ""}`}>
      {note.summary &&
        (note.citations.length ? (
          <details>
            <summary>
              {/* One item, so a long publisher name wraps beside the icon, not below it. */}
              <span>
                <span aria-hidden="true">{icon} </span>
                {note.summary}
              </span>
              {/* Visible cue only; screen readers already announce expanded/collapsed. */}
              <span className="source-toggle" aria-hidden="true">
                <span className="when-closed">Show sources ▸</span>
                <span className="when-open">Hide sources ▾</span>
              </span>
            </summary>
            <ul>
              {note.citations.map((c) => {
                const reviewed = formatReviewed(c.reviewed_at);
                return (
                  <li key={c.source_id}>
                    <a href={c.url} target="_blank" rel="noopener noreferrer">
                      {c.title}
                      <span className="sr-only"> (opens in a new tab)</span>
                    </a>
                    <span className="source-meta">
                      {" "}
                      — {c.publisher}
                      {reviewed && ` · Reviewed ${reviewed}`}
                    </span>
                  </li>
                );
              })}
            </ul>
          </details>
        ) : (
          <p className="source-summary">
            <span aria-hidden="true">{icon} </span>
            {note.summary}
          </p>
        ))}
      {note.notes.map((text) => (
        <p key={text} className="source-limit">
          <span aria-hidden="true">⚠ </span>
          {text}
        </p>
      ))}
    </div>
  );
}
