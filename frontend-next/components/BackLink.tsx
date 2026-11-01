import Link from "next/link";

/** The phone-only button back to the conversation list (hidden on wide
    screens, where the list is beside the page). "Back" rather than
    "Conversations": the longer label left too little room for the page
    title beside it ("New conversati / on"). */
export function BackLink() {
  return (
    <Link className="btn back-link" href="/chat" aria-label="Back to conversations">
      ← Back
    </Link>
  );
}
