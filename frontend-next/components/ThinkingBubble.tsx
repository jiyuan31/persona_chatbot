import { useEffect, useState } from "react";
import { mediaUrl } from "@/lib/media";

/** When the wording changes, in seconds since the message was sent. */
export const THINKING_STAGES = [
  { after: 0, text: "Thinking…" },
  { after: 10, text: "Still thinking. Longer messages can take a little more time." },
  { after: 40, text: "This is taking longer than usual. You can keep waiting." },
] as const;

/** The words for a wait of ``seconds``. */
export function thinkingText(seconds: number): string {
  let text: string = THINKING_STAGES[0].text;
  for (const stage of THINKING_STAGES) if (seconds >= stage.after) text = stage.text;
  return text;
}

/**
 * While a reply is on its way: a reply bubble with the assistant's name and
 * picture, three gently pulsing dots and calm words, where the reply will
 * appear. No running seconds count: it added pressure without saying whether
 * anything was wrong. The words change twice (THINKING_STAGES), so a screen
 * reader hears "Thinking…" once and then only those two notes, not a number
 * every second. The dots stand still where reduced motion is asked for.
 */
export function ThinkingBubble({ assistantName, avatarUrl }: { assistantName: string; avatarUrl?: string | null }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    // Wake only when the words are due to change.
    const timers = THINKING_STAGES.slice(1).map((stage) =>
      setTimeout(() => setSeconds(stage.after), stage.after * 1000),
    );
    return () => timers.forEach(clearTimeout);
  }, []);
  const thumb = mediaUrl(avatarUrl);
  return (
    <div className="bubble assistant thinking-bubble">
      <div className="who">
        {thumb && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={thumb} alt="" width={36} height={36} style={{ borderRadius: "50%", marginRight: 8, verticalAlign: "middle" }} />
        )}
        {assistantName}
      </div>
      <p className="thinking" role="status">
        <span className="thinking-dots" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
        {thinkingText(seconds)}
      </p>
    </div>
  );
}
