export const keys = {
  lists: ["conversations"] as const,
  /** The sidebar list; `search` is the "Find a conversation" text ("" for none). */
  list: (status: "active" | "archived", search = "") => ["conversations", status, search] as const,
  detail: (id: string) => ["conversation", id] as const,
  onboarding: ["onboarding"] as const,
  accessibility: ["accessibility"] as const,
  memories: ["memories"] as const,
  mood: ["mood"] as const,
  /** Mood check-ins (app/chat/check-in), also shown on Your mood. */
  checkIns: ["mood-check-ins"] as const,
  /** The last day's moods from conversations, for the Check-in page (not Your mood's longer list). */
  moodToday: ["mood-today"] as const,
  /** Photo album (app/chat/photos). */
  photos: ["photos"] as const,
  /** Optional questionnaires; `questionnaireHistory` is one questionnaire's past results. */
  wellbeing: ["wellbeing"] as const,
  questionnaireHistory: (id: string) => ["wellbeing", "history", id] as const,
  greeting: (
    sessionType: string,
    localHour: number,
    variant: number,
    focus = "self",
    askMood = false,
    photoId: string | null = null,
    topic: string | null = null,
  ) => ["greeting", sessionType, localHour, variant, focus, askMood, photoId, topic] as const,
  journal: ["journal"] as const,
  groups: ["community-groups"] as const,
  articles: ["community-articles"] as const,
  authConfig: ["auth-config"] as const,
  me: ["me"] as const,
  profile: ["profile"] as const,
  profileSchema: ["profile-schema"] as const,
  reminders: ["reminders"] as const,
  /** What the user sent from Send feedback. */
  appFeedback: ["app-feedback"] as const,
  /** Reminders waiting for an answer; polled every minute. */
  dueReminders: ["reminders", "due"] as const,
  /** "Remember this?" offers from replies, per conversation. Client-only (never fetched). */
  memoryOffers: (conversationId: string) => ["memory-offers", conversationId] as const,
  /** Memories saved at the user's request in this conversation, for Undo. Client-only. */
  savedMemories: (conversationId: string) => ["saved-memories", conversationId] as const,
  /** One-shot flag: this conversation was just created by sending from "New conversation". Client-only. */
  justStarted: (conversationId: string) => ["just-started", conversationId] as const,
};
