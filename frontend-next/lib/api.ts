import type {
  AccessibilitySchema,
  AccessibilityValues,
  AppFeedback,
  AuthConfig,
  BrowseArticleList,
  CommunityGroupList,
  AvatarCatalog,
  ChatInteraction,
  ChatResponse,
  CheckInFrequency,
  CheckInMood,
  MoodEntry,
  MoodHistory,
  MoodSource,
  QuestionnaireResult,
  WellbeingOverview,
  ConversationDetail,
  ConversationFocus,
  ConversationList,
  ConversationSummary,
  CreatedConversation,
  DueReminder,
  Reminder,
  ReminderInput,
  PushConfig,
  GreetingOptions,
  GameAction,
  GameBest,
  GameCollection,
  GameDefinition,
  GameSession,
  MemoryCandidate,
  MemoryList,
  MemorySettings,
  MemorySubject,
  MessageFeedback,
  MessagesPage,
  OnboardingStatus,
  PersonaFieldValue,
  PersonaSchema,
  ProfileFieldValue,
  ProfileSchema,
  UserProfile,
  JournalEntry,
  JournalSummary,
  LoginPollStatus,
  PrivacyMode,
  SessionType,
  SessionUser,
  SignInSource,
  SpeechTranscript,
} from "./types";
import { parseDateSearch } from "./dateSearch";
import { browserTimeZone } from "./reminders";
import { readEvents } from "./sse";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code?: string,
    message?: string,
    public retryAfter?: number,
    /** The raw `detail`, e.g. per-field `errors` on a 422. */
    public detail?: unknown,
  ) {
    super(message);
  }
}
export class SessionReplacedError extends ApiError {}

/** The browser's time zone ("America/New_York"), or nothing if it can't tell. */
function timeZone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}

async function request<T>(path: string, init: RequestInit = {}, retried = false): Promise<T> {
  const isForm = init.body instanceof FormData;
  // Games count a sticker day from the player's own midnight, not the server's.
  const zone = /^\/(games|game-sessions)\//.test(path) ? timeZone() : undefined;
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: {
      ...(isForm ? {} : { "Content-Type": "application/json" }),
      "x-pb-client": "1",
      ...(zone ? { "x-time-zone": zone } : {}),
      ...init.headers,
    },
  });
  if (res.status === 401) {
    await fetch("/api/session", { method: "POST" });
    if (!retried && (init.method ?? "GET") === "GET") return request<T>(path, init, true);
    throw new SessionReplacedError(
      401,
      "SESSION_REPLACED",
      "Your session expired and was refreshed. Please try again.",
    );
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw apiError(res.status, body?.detail, Number(res.headers.get("retry-after")) || undefined);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

function apiError(status: number, detail: unknown, retryAfter?: number) {
  const fields = typeof detail === "object" && detail ? (detail as { code?: string; message?: string }) : null;
  return new ApiError(
    status,
    fields ? fields.code : undefined,
    fields ? fields.message : (detail as string | undefined),
    retryAfter,
    detail,
  );
}

/**
 * POST /chat/stream: `onText` gets checked reply text as it is written; the
 * result is the same as /chat's, and its message replaces the streamed text.
 */
async function streamChat(body: object, onText: (text: string) => void): Promise<ChatResponse> {
  const res = await fetch("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json", "x-pb-client": "1" },
    body: JSON.stringify(body),
  });
  if (res.status === 401) {
    await fetch("/api/session", { method: "POST" });
    throw new SessionReplacedError(
      401,
      "SESSION_REPLACED",
      "Your session expired and was refreshed. Please try again.",
    );
  }
  if (!res.ok || !res.body) {
    const errorBody = await res.json().catch(() => ({}));
    throw apiError(res.status, errorBody?.detail, Number(res.headers.get("retry-after")) || undefined);
  }
  let result: ChatResponse | null = null;
  let failure: ApiError | null = null;
  await readEvents(res.body, ({ event, data }) => {
    if (event === "delta") onText((data as { text: string }).text);
    else if (event === "done") result = data as ChatResponse;
    else if (event === "error") {
      const { status, detail } = data as { status: number; detail: unknown };
      failure = apiError(status, detail);
    }
  });
  if (failure) throw failure;
  if (!result) throw new ApiError(0, undefined, "The reply was interrupted.");
  return result;
}

const enc = encodeURIComponent;

export const api = {
  session: (): Promise<{ user?: SessionUser; replaced: boolean }> =>
    fetch("/api/session", { method: "POST" }).then((r) => r.json()),
  onboarding: () => request<OnboardingStatus>("/users/me/onboarding"),
  personaSchema: () => request<PersonaSchema>("/persona/schema"),
  avatarCatalog: () => request<AvatarCatalog>("/avatars/catalog"),
  completeOnboarding: (
    personaValues: Record<string, PersonaFieldValue>,
    catalogAvatarId: string | null,
  ) =>
    request<OnboardingStatus>("/users/me/onboarding", {
      method: "PUT",
      body: JSON.stringify({ persona_values: personaValues, catalog_avatar_id: catalogAvatarId }),
    }),
  // A search that is a date ("yesterday", "3 November") asks for that day or
  // period (lib/dateSearch.ts); anything else is a word search.
  listConversations: (offset = 0, status: "active" | "archived" = "active", limit = 20, search = "") => {
    const dates = search ? parseDateSearch(search) : null;
    return request<ConversationList>(
      `/conversations?offset=${offset}&limit=${limit}&status=${status}` +
        (dates
          ? `&since=${encodeURIComponent(dates.since.toISOString())}&until=${encodeURIComponent(dates.until.toISOString())}`
          : search
            ? `&q=${encodeURIComponent(search)}`
            : ""),
    );
  },
  createConversation: (
    privacyMode: PrivacyMode = "saved",
    sessionType: SessionType = "talk",
    greeting: GreetingOptions | null = null,
    focus: ConversationFocus = "self",
    /** A saved Journal summary to use as background (the user's choice). */
    contextEntryId: string | null = null,
  ) =>
    request<CreatedConversation>("/conversations", {
      method: "POST",
      body: JSON.stringify({
        privacy_mode: privacyMode,
        session_type: sessionType,
        greeting,
        focus,
        ...(contextEntryId ? { context_entry_id: contextEntryId } : {}),
      }),
    }),
  /** The greeting for the empty new-conversation screen; the same options save it on create. */
  greetingPreview: (sessionType: SessionType, greeting: GreetingOptions, focus: ConversationFocus = "self") =>
    request<{ message: string; asks_mood?: boolean }>(
      `/conversations/greeting?session_type=${sessionType}&local_hour=${greeting.local_hour}&variant=${greeting.variant}&focus=${focus}${greeting.ask_mood ? "&ask_mood=true" : ""}`,
    ),
  /** A private summary for the user to read; the server does not store it. */
  journalSummary: (conversationId: string) =>
    request<JournalSummary>(`/conversations/${enc(conversationId)}/summary`, { method: "POST" }),
  journal: () => request<{ entries: JournalEntry[] }>("/users/me/summaries"),
  /** Summaries already saved from one conversation, newest first. */
  journalFor: (conversationId: string) =>
    request<{ entries: JournalEntry[] }>(`/users/me/summaries?conversation_id=${enc(conversationId)}`),
  communityGroups: () => request<CommunityGroupList>("/community/groups"),
  browseArticles: () => request<BrowseArticleList>("/community/articles"),
  saveJournalEntry: (entry: {
    conversation_id: string;
    kind: "summary" | "entry";
    title?: string;
    summary?: string | null;
    /** Replace this earlier save of the same conversation instead of adding one. */
    replaces_entry_id?: string;
  }) => request<JournalEntry>("/users/me/summaries", { method: "POST", body: JSON.stringify(entry) }),
  /** Change a saved summary's name and text (the saved conversation is never edited). */
  updateJournalEntry: (id: string, changes: { title: string; summary: string }) =>
    request<JournalEntry>(`/users/me/summaries/${enc(id)}`, { method: "PATCH", body: JSON.stringify(changes) }),
  deleteJournalEntry: (id: string) => request<void>(`/users/me/summaries/${enc(id)}`, { method: "DELETE" }),
  authConfig: () => request<AuthConfig>("/auth/config"),
  me: () => request<{ user: SessionUser }>("/auth/me"),
  /** `source`: where the sign-in started, for counting (backend/auth/report.py). */
  startLogin: (source: SignInSource) =>
    request<{ flow_id: string; authorization_url: string; expires_in: number }>("/auth/login/start", {
      method: "POST",
      body: JSON.stringify({ source }),
    }),
  /** The Welcome screen was shown, or "Start without signing in" chosen. */
  welcomeEvent: (event: "shown" | "guest") =>
    request<{ recorded: boolean }>("/auth/welcome-event", { method: "POST", body: JSON.stringify({ event }) }),
  /** Not `request()`: failure statuses still carry a `status` body to show. */
  pollLogin: async (flowId: string): Promise<{ status: LoginPollStatus }> => {
    const res = await fetch(`/api/auth/login/poll/${enc(flowId)}`, { cache: "no-store" });
    const body = await res.json().catch(() => ({}));
    return { status: (body?.status as LoginPollStatus) ?? "failed" };
  },
  logout: () => request<unknown>("/auth/logout", { method: "POST", body: "{}" }),
  getConversation: (id: string) => request<ConversationDetail>(`/conversations/${enc(id)}`),
  /** Rating a reply again replaces the earlier rating. */
  rateReply: (messageId: string, feedback: Pick<MessageFeedback, "rating" | "reasons" | "comment">) =>
    request<MessageFeedback>(`/messages/${enc(messageId)}/feedback`, {
      method: "PUT",
      body: JSON.stringify(feedback),
    }),
  /** `images`: already redrawn by lib/images.ts (PNG or JPEG). */
  sendFeedback: (feedback: Pick<AppFeedback, "kind" | "area" | "message">, images: Blob[] = []) => {
    const form = new FormData();
    form.append("kind", feedback.kind);
    if (feedback.area) form.append("area", feedback.area);
    form.append("message", feedback.message);
    images.forEach((image, n) => form.append("images", image, `picture-${n + 1}.${image.type === "image/png" ? "png" : "jpg"}`));
    return request<AppFeedback>("/users/me/feedback", { method: "POST", body: form });
  },
  myFeedback: () => request<{ items: AppFeedback[] }>("/users/me/feedback"),
  feedbackImageUrl: (imageId: string) => `/api/users/me/feedback/images/${enc(imageId)}`,
  removeRating: (messageId: string) =>
    request<void>(`/messages/${enc(messageId)}/feedback`, { method: "DELETE" }),
  olderMessages: (id: string, before: string) =>
    request<MessagesPage>(`/conversations/${enc(id)}/messages?before=${enc(before)}`),
  updateConversation: (
    id: string,
    patch: { title?: string; status?: "active" | "archived"; clear_context?: boolean },
  ) =>
    request<ConversationSummary>(`/conversations/${enc(id)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteConversation: (id: string) =>
    request<void>(`/conversations/${enc(id)}`, { method: "DELETE" }),
  games: () => request<{ games: GameDefinition[] }>("/games"),
  /** The player's best score in each game, at each level or topic. */
  gameBests: () => request<{ bests: GameBest[] }>("/games/bests"),
  /** The stickers earned by finishing games. */
  gameCollection: () => request<GameCollection>("/games/collection"),
  /** `conversationId` null: a game from the Games page, outside any conversation. */
  startGame: (gameId: string, conversationId: string | null, preferences: Record<string, unknown> = {}) =>
    request<GameSession>(`/games/${enc(gameId)}/sessions`, {
      method: "POST",
      body: JSON.stringify({ conversation_id: conversationId, preferences }),
    }),
  gameSession: (sessionId: string) => request<GameSession>(`/game-sessions/${enc(sessionId)}`),
  gameAction: (sessionId: string, action: GameAction) =>
    request<GameSession>(`/game-sessions/${enc(sessionId)}/actions`, {
      method: "POST",
      body: JSON.stringify({ action }),
    }),
  memories: () => request<MemoryList>("/users/me/memories"),
  setMemoryEnabled: (enabled: boolean) =>
    request<MemorySettings>("/users/me/memory-settings", {
      method: "PUT",
      body: JSON.stringify({ memory_enabled: enabled }),
    }),
  /** Moods noted in saved conversations, newest first (backend/mood/routes.py). */
  moodHistory: (days = 30) => request<MoodHistory>(`/users/me/mood?days=${days}`),
  correctMood: (id: string, mood: CheckInMood) =>
    request<MoodEntry>(`/users/me/mood/${enc(id)}`, { method: "PATCH", body: JSON.stringify({ mood }) }),
  forgetMood: (id: string) => request<void>(`/users/me/mood/${enc(id)}`, { method: "DELETE" }),
  /** Optional wellbeing questionnaires and their last results (backend/wellbeing/routes.py). */
  wellbeing: () => request<WellbeingOverview>("/users/me/wellbeing"),
  answerQuestionnaire: (id: string, answers: number[]) =>
    request<QuestionnaireResult>(`/users/me/wellbeing/${enc(id)}`, {
      method: "POST",
      body: JSON.stringify({ answers }),
    }),
  questionnaireHistory: (id: string) => request<QuestionnaireResult[]>(`/users/me/wellbeing/${enc(id)}/history`),
  deleteQuestionnaireResult: (id: string) =>
    request<void>(`/users/me/wellbeing/responses/${enc(id)}`, { method: "DELETE" }),
  setMoodTracking: (enabled: boolean) =>
    request<MemorySettings>("/users/me/memory-settings", {
      method: "PUT",
      body: JSON.stringify({ mood_tracking_enabled: enabled }),
    }),
  setCheckInFrequency: (frequency: CheckInFrequency) =>
    request<MemorySettings>("/users/me/memory-settings", {
      method: "PUT",
      body: JSON.stringify({ check_in_frequency: frequency }),
    }),
  addMemory: (memory: { value: string; memory_type: string; subject: MemorySubject }) =>
    request<MemoryCandidate>("/users/me/memories", { method: "POST", body: JSON.stringify(memory) }),
  decideMemory: (id: string, decision: "confirm" | "reject") =>
    request<unknown>(`/users/me/memories/${enc(id)}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    }),
  updateMemory: (id: string, value: string) =>
    request<unknown>(`/users/me/memories/${enc(id)}`, {
      method: "PATCH",
      body: JSON.stringify({ value }),
    }),
  deleteMemory: (id: string) =>
    request<unknown>(`/users/me/memories/${enc(id)}`, { method: "DELETE" }),
  /** Deletes every memory, or only those about `subject` (e.g. "care_recipient"). */
  deleteAllMemories: (subject?: MemorySubject) =>
    request<unknown>(subject ? `/users/me/memories?subject=${enc(subject)}` : "/users/me/memories", {
      method: "DELETE",
    }),
  accessibility: () => request<{ values: AccessibilityValues }>("/users/me/accessibility"),
  reminders: () => request<{ reminders: Reminder[] }>("/users/me/reminders"),
  /** `proposalMessageId`: confirming a reminder offered under that reply in chat. */
  createReminder: (reminder: ReminderInput, proposalMessageId?: string) =>
    request<Reminder>("/users/me/reminders", {
      method: "POST",
      body: JSON.stringify({ ...reminder, ...(proposalMessageId ? { proposal_message_id: proposalMessageId } : {}) }),
    }),
  updateReminder: (id: string, changes: Partial<ReminderInput> & { status?: Reminder["status"] }) =>
    request<Reminder>(`/users/me/reminders/${enc(id)}`, { method: "PATCH", body: JSON.stringify(changes) }),
  deleteReminder: (id: string) => request<void>(`/users/me/reminders/${enc(id)}`, { method: "DELETE" }),
  dismissReminderProposal: (messageId: string) =>
    request<void>(`/users/me/reminders/proposals/${enc(messageId)}/dismiss`, { method: "POST" }),
  dueReminders: () => request<{ due: DueReminder[] }>("/users/me/reminders/due"),
  answerReminder: (deliveryId: string, action: "done" | "snooze" | "skip", minutes = 10) =>
    request<{ response: string; snoozed_until: string | null }>(
      `/users/me/reminders/deliveries/${enc(deliveryId)}/response`,
      { method: "POST", body: JSON.stringify({ action, minutes }) },
    ),
  pushConfig: () => request<PushConfig>("/users/me/push"),
  savePushSubscription: (subscription: PushSubscriptionJSON) =>
    request<void>("/users/me/push/subscription", { method: "PUT", body: JSON.stringify(subscription) }),
  deletePushSubscription: (endpoint: string) =>
    request<void>("/users/me/push/subscription", { method: "DELETE", body: JSON.stringify({ endpoint }) }),
  accessibilitySchema: () => request<AccessibilitySchema>("/accessibility/schema"),
  saveAccessibility: (values: AccessibilityValues) =>
    request<{ values: AccessibilityValues }>("/users/me/accessibility", {
      method: "PUT",
      body: JSON.stringify({ values }),
    }),
  transcribe: (audio: Blob, language: string) => {
    const form = new FormData();
    const ext = audio.type.includes("mp4") ? "m4a" : audio.type.includes("ogg") ? "ogg" : "webm";
    form.append("audio", audio, `voice.${ext}`);
    form.append("language", language);
    return request<SpeechTranscript>("/speech/transcribe", { method: "POST", body: form });
  },
  // recent_history is intentionally not sent: the backend reads stored history.
  sendMessage: (conversationId: string, message: string, interaction?: ChatInteraction, checkInMood?: CheckInMood) =>
    request<ChatResponse>("/chat", {
      method: "POST",
      body: JSON.stringify({
        conversation_id: conversationId,
        message,
        timezone: browserTimeZone(),
        ...(interaction ? { interaction } : {}),
        ...(checkInMood ? { check_in_mood: checkInMood } : {}),
      }),
    }),
  streamMessage: (
    conversationId: string,
    message: string,
    interaction: ChatInteraction | undefined,
    onText: (text: string) => void,
    /** Editing the last message: the saved message (and its reply) this one replaces. */
    replacesMessageId?: string,
    /** A mood button was pressed, under a caregiver check-in or under the greeting. */
    checkInMood?: CheckInMood,
    moodSource?: MoodSource,
  ) =>
    streamChat(
      {
        conversation_id: conversationId,
        message,
        // For "Remind me ... at 8": the time is the user's own local time.
        timezone: browserTimeZone(),
        ...(interaction ? { interaction } : {}),
        ...(replacesMessageId ? { replaces_message_id: replacesMessageId } : {}),
        ...(checkInMood ? { check_in_mood: checkInMood } : {}),
        ...(checkInMood && moodSource ? { mood_source: moodSource } : {}),
      },
      onText,
    ),
  savePersona: (values: Record<string, PersonaFieldValue>) =>
    request<{ values: Record<string, PersonaFieldValue> }>("/users/me/persona", {
      method: "PUT",
      body: JSON.stringify({ values }),
    }),
  profileSchema: () => request<ProfileSchema>("/user-profile/schema"),
  /** null until the user first saves their profile. */
  profile: () => request<UserProfile | null>("/users/me/profile"),
  /**
   * A country and city that seem to disagree are answered 409 PLACE_MISMATCH;
   * `confirmPlace` saves them anyway once the user has confirmed.
   */
  saveProfile: (values: Record<string, ProfileFieldValue>, { confirmPlace = false } = {}) =>
    request<UserProfile>("/users/me/profile", {
      method: "PUT",
      body: JSON.stringify({ values, ...(confirmPlace ? { confirm_place: true } : {}) }),
    }),
};
