export const keys = {
  lists: ["conversations"] as const,
  list: (status: "active" | "archived") => ["conversations", status] as const,
  detail: (id: string) => ["conversation", id] as const,
  onboarding: ["onboarding"] as const,
  accessibility: ["accessibility"] as const,
  memories: ["memories"] as const,
  journal: ["journal"] as const,
  /** "Remember this?" offers from replies, per conversation. Client-only (never fetched). */
  memoryOffers: (conversationId: string) => ["memory-offers", conversationId] as const,
  /** One-shot flag: open the game menu once this (just created) conversation mounts. */
  openGame: (conversationId: string) => ["open-game", conversationId] as const,
};
