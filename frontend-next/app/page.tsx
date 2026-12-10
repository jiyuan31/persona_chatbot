import { redirect } from "next/navigation";
import { CHECK_IN_HREF } from "@/lib/appNav";

/** Opening the app starts with the mood check-in; the main menu goes on from there. */
export default function Home() {
  redirect(CHECK_IN_HREF);
}
