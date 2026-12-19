import { queryOptions, type QueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { keys } from "./queryKeys";
import { SETTINGS_HUB } from "./settingsHub";

/**
 * The queries each page loads, shared by the page and by `prefetchPage`, so
 * data fetched while the user hovers a link is exactly what the page reads.
 *
 * Lists that change outside the page (memories are saved after chat turns)
 * have a short staleTime: long enough that a prefetch just before the click
 * is not fetched again on arrival, short enough to stay current.
 */
export const pageQueries = {
  memories: queryOptions({ queryKey: keys.memories, queryFn: api.memories, staleTime: 10_000 }),
  journal: queryOptions({ queryKey: keys.journal, queryFn: api.journal, staleTime: 10_000 }),
  groups: queryOptions({ queryKey: keys.groups, queryFn: api.communityGroups, staleTime: 5 * 60_000 }),
  articles: queryOptions({ queryKey: keys.articles, queryFn: api.browseArticles, staleTime: 5 * 60_000 }),
  me: queryOptions({ queryKey: keys.me, queryFn: api.me, staleTime: 10_000 }),
  authConfig: queryOptions({ queryKey: keys.authConfig, queryFn: api.authConfig, staleTime: Infinity }),
  profile: queryOptions({ queryKey: keys.profile, queryFn: api.profile, staleTime: 5 * 60_000 }),
  profileSchema: queryOptions({ queryKey: keys.profileSchema, queryFn: api.profileSchema, staleTime: Infinity }),
  personaSchema: queryOptions({ queryKey: ["persona-schema"], queryFn: api.personaSchema, staleTime: Infinity }),
  onboarding: queryOptions({ queryKey: keys.onboarding, queryFn: api.onboarding, staleTime: 5 * 60_000 }),
  // Same key and shape as useAccessibilityValues, which applies them to the page.
  accessibility: queryOptions({
    queryKey: keys.accessibility,
    queryFn: async () => (await api.accessibility()).values,
    staleTime: 5 * 60_000,
  }),
  accessibilitySchema: queryOptions({ queryKey: ["accessibility-schema"], queryFn: api.accessibilitySchema, staleTime: Infinity }),
  games: queryOptions({ queryKey: ["games"], queryFn: api.games, staleTime: 10 * 60_000 }),
  // Refreshed when a game finishes (components/GamePanel.tsx).
  gameBests: queryOptions({ queryKey: ["game-bests"], queryFn: async () => (await api.gameBests()).bests }),
  gameCollection: queryOptions({ queryKey: ["game-collection"], queryFn: api.gameCollection }),
  reminders: queryOptions({
    queryKey: keys.reminders,
    queryFn: async () => (await api.reminders()).reminders,
    staleTime: 10_000,
  }),
  wellbeing: queryOptions({ queryKey: keys.wellbeing, queryFn: api.wellbeing, staleTime: 10_000 }),
  photos: queryOptions({ queryKey: keys.photos, queryFn: api.photos, staleTime: 30_000 }),
  // Two months, as Your mood shows (app/chat/mood daysShown is at most 62 days).
  checkIns: queryOptions({
    queryKey: keys.checkIns,
    queryFn: async () => (await api.checkIns(62)).check_ins,
    staleTime: 10_000,
  }),
  // The last day's moods from conversations: a mood answered in Chat today
  // is the Check-in page's answer too (lib/checkIn.ts todaysAnswer).
  moodToday: queryOptions({
    queryKey: keys.moodToday,
    queryFn: async () => (await api.moodHistory(1)).entries,
    staleTime: 10_000,
  }),
  appFeedback: queryOptions({
    queryKey: keys.appFeedback,
    queryFn: async () => (await api.myFeedback()).items,
    staleTime: 60_000,
  }),
  conversation: (id: string) =>
    queryOptions({
      queryKey: keys.detail(id),
      queryFn: () => api.getConversation(id),
      staleTime: 30_000,
      // An HTTP error (a deleted conversation) is final; a network one is retried.
      retry: (count, err) => !(err as { status?: number }).status && count < 2,
    }),
};

/** The queries a link's page will need, by its path. */
export function queriesFor(href: string) {
  switch (href) {
    case "/chat/memories":
      return [pageQueries.memories];
    case "/chat/summaries":
      return [pageQueries.journal];
    case "/chat/history": // not a conversation id; the list loads its own pages
      return [];
    case "/chat/groups":
      return [pageQueries.groups, pageQueries.articles, pageQueries.profile];
    case "/chat/profile":
      return [pageQueries.profileSchema, pageQueries.profile];
    case "/chat/settings":
      return [pageQueries.personaSchema, pageQueries.onboarding];
    case "/chat/accessibility":
      return [pageQueries.accessibilitySchema, pageQueries.accessibility];
    case "/chat/account":
      return [pageQueries.me, pageQueries.authConfig];
    case SETTINGS_HUB: // "Guest" on Account, plus the text-size buttons
      return [pageQueries.me, pageQueries.authConfig, pageQueries.accessibility];
    case "/chat/games": // not a conversation id
      return [pageQueries.games, pageQueries.gameCollection];
    case "/chat/games/album": // the sticker album
      return [pageQueries.gameCollection];
    case "/chat/reminders":
      return [pageQueries.reminders];
    case "/chat/feedback":
      return [pageQueries.appFeedback];
    case "/chat/wellbeing": // not a conversation id
      return [pageQueries.wellbeing];
    case "/chat/photos": // not a conversation id
      return [pageQueries.photos];
    case "/chat/check-in": // not a conversation id
      return [pageQueries.checkIns, pageQueries.moodToday, pageQueries.wellbeing];
    case "/chat/mood": // not a conversation id; the page also reads the Mood tracking setting
      return [pageQueries.memories, pageQueries.checkIns];
  }
  const conversation = /^\/chat\/([^/]+)$/.exec(href);
  if (conversation && conversation[1] !== "new") return [pageQueries.conversation(conversation[1])];
  return [];
}

/**
 * Start loading a page's data before the user arrives (on hover or focus of
 * its link). Fresh data is not fetched again, and a failure is left for the
 * page to retry and report.
 */
export function prefetchPage(qc: QueryClient, href: string) {
  for (const query of queriesFor(href)) {
    // The options types differ per query; each is valid on its own.
    void qc.prefetchQuery(query as Parameters<QueryClient["prefetchQuery"]>[0]);
  }
}
