import Link from "next/link";
import { MenuIcon } from "@/components/MenuIcons";
import { SETTINGS_HUB } from "@/lib/settingsHub";

/** The button back to History. Not shown on Chat pages any more, where
    the top bar has History (styles/layout.css .chat-shell). "Back" rather than
    "Conversations": the longer label left too little room for the page
    title beside it ("New conversati / on").

    `toSettings`: a page reached from the Settings page goes back there,
    shown at every width. */
export function BackLink({ toSettings = false }: { toSettings?: boolean }) {
  return (
    <Link
      className={toSettings ? "btn back-link back-to-settings" : "btn back-link"}
      href={toSettings ? SETTINGS_HUB : "/chat/history"}
      aria-label={toSettings ? "Back to settings" : "Back to conversations"}
    >
      <MenuIcon name="back" />
      Back
    </Link>
  );
}
