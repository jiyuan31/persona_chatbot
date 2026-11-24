import Link from "next/link";
import { MOOD_HREF, WELLBEING_HREF } from "@/lib/wellbeing";

/** The Wellbeing tile's two pages: the check-ins and the mood noted in conversations. */
export function WellbeingTabs({ current }: { current: "check-ins" | "mood" }) {
  return (
    <nav className="wellbeing-tabs" aria-label="Wellbeing">
      <Link href={WELLBEING_HREF} className="wellbeing-tab" aria-current={current === "check-ins" ? "page" : undefined}>
        Check-ins
      </Link>
      <Link href={MOOD_HREF} className="wellbeing-tab" aria-current={current === "mood" ? "page" : undefined}>
        Your mood
      </Link>
    </nav>
  );
}
