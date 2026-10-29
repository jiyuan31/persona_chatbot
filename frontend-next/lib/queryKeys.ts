export const keys = {
  lists: ["conversations"] as const,
  list: (status: "active" | "archived") => ["conversations", status] as const,
  detail: (id: string) => ["conversation", id] as const,
  onboarding: ["onboarding"] as const,
  accessibility: ["accessibility"] as const,
  memories: ["memories"] as const,
  greeting: (sessionType: string, localHour: number, variant: number, focus = "self") =>
    ["greeting", sessionType, localHour, variant, focus] as const,
  journal: ["journal"] as const,
  groups: ["community-groups"] as const,
  authConfig: ["auth-config"] as const,
  me: ["me"] as const,
  profile: ["profile"] as const,
  profileSchema: ["profile-schema"] as const,
  /** "Remember this?" offers from replies, per conversation. Client-only (never fetched). */
  memoryOffers: (conversationId: string) => ["memory-offers", conversationId] as const,
  /** Memories saved at the user's request in this conversation, for Undo. Client-only. */
  savedMemories: (conversationId: string) => ["saved-memories", conversationId] as const,
  /** One-shot flag: open the game menu once this (just created) conversation mounts. */
  openGame: (conversationId: string) => ["open-game", conversationId] as const,
};
