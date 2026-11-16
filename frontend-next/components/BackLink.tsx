import Link from "next/link";
import { MenuIcon } from "@/components/MenuIcons";
import { SETTINGS_HUB } from "@/lib/settingsHub";

/** The phone-only button back to the conversation list (hidden on wide
    screens, where the list is beside the page). "Back" rather than
    "Conversations": the longer label left too little room for the page
    title beside it ("New conversati / on").

    `toSettings`: a page reached from the Settings page goes back there. */
export function BackLink({ toSettings = false }: { toSettings?: boolean }) {
  return (
    <Link
      className="btn back-link"
      href={toSettings ? SETTINGS_HUB : "/chat"}
      aria-label={toSettings ? "Back to settings" : "Back to conversations"}
    >
      <MenuIcon name="back" />
      Back
    </Link>
  );
}
