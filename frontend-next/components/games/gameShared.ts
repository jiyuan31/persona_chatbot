import type { GameView } from "@/lib/types";

/** A session that is over: played to the end, or stopped. */
export const FINISHED = new Set(["completed", "cancelled"]);

/** Screens whose message is the question to answer: shown larger, as the thing to respond to. */
export const ASKS = new Set<GameView["type"]>(["choice", "image_choice", "text_input"]);
