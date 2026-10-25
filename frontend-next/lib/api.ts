import type {
  AccessibilityValues,
  AuthConfig,
  AvatarCatalog,
  ChatInteraction,
  ChatResponse,
  ConversationDetail,
  ConversationList,
  ConversationSummary,
  CreatedConversation,
  GreetingOptions,
  GameAction,
  GameDefinition,
  GameSession,
  MemoryList,
  MemorySubject,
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
  SpeechTranscript,
} from "./types";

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

async function request<T>(path: string, init: RequestInit = {}, retried = false): Promise<T> {
  const isForm = init.body instanceof FormData;
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: {
      ...(isForm ? {} : { "Content-Type": "application/json" }),
      "x-pb-client": "1",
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
    const detail = body?.detail;
    const retryAfter = Number(res.headers.get("retry-after")) || undefined;
    throw new ApiError(
      res.status,
      typeof detail === "object" && detail ? detail.code : undefined,
      typeof detail === "object" && detail ? detail.message : detail,
      retryAfter,
      detail,
    );
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

const enc = encodeURIComponent;

export const api = {
  session: (): Promise<{ replaced: boolean }> =>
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
  listConversations: (offset = 0, status: "active" | "archived" = "active", limit = 20) =>
    request<ConversationList>(`/conversations?offset=${offset}&limit=${limit}&status=${status}`),
  createConversation: (
    privacyMode: PrivacyMode = "saved",
    sessionType: SessionType = "talk",
    greeting: GreetingOptions | null = null,
  ) =>
    request<CreatedConversation>("/conversations", {
      method: "POST",
      body: JSON.stringify({ privacy_mode: privacyMode, session_type: sessionType, greeting }),
    }),
  /** The greeting for the empty new-conversation screen; the same options save it on create. */
  greetingPreview: (sessionType: SessionType, greeting: GreetingOptions) =>
    request<{ message: string }>(
      `/conversations/greeting?session_type=${sessionType}&local_hour=${greeting.local_hour}&variant=${greeting.variant}`,
    ),
  /** A private summary for the user to read; the server does not store it. */
  journalSummary: (conversationId: string) =>
    request<JournalSummary>(`/conversations/${enc(conversationId)}/journal-summary`, { method: "POST" }),
  journal: () => request<{ entries: JournalEntry[] }>("/users/me/journal"),
  saveJournalEntry: (entry: {
    conversation_id: string;
    kind: "summary" | "entry";
    title?: string;
    summary?: string | null;
  }) => request<JournalEntry>("/users/me/journal", { method: "POST", body: JSON.stringify(entry) }),
  deleteJournalEntry: (id: string) => request<void>(`/users/me/journal/${enc(id)}`, { method: "DELETE" }),
  authConfig: () => request<AuthConfig>("/auth/config"),
  me: () => request<{ user: SessionUser }>("/auth/me"),
  startLogin: () =>
    request<{ flow_id: string; authorization_url: string; expires_in: number }>("/auth/login/start", {
      method: "POST",
      body: "{}",
    }),
  /** Not `request()`: failure statuses still carry a `status` body to show. */
  pollLogin: async (flowId: string): Promise<{ status: LoginPollStatus }> => {
    const res = await fetch(`/api/auth/login/poll/${enc(flowId)}`, { cache: "no-store" });
    const body = await res.json().catch(() => ({}));
    return { status: (body?.status as LoginPollStatus) ?? "failed" };
  },
  logout: () => request<unknown>("/auth/logout", { method: "POST", body: "{}" }),
  getConversation: (id: string) => request<ConversationDetail>(`/conversations/${enc(id)}`),
  olderMessages: (id: string, before: string) =>
    request<MessagesPage>(`/conversations/${enc(id)}/messages?before=${enc(before)}`),
  updateConversation: (id: string, patch: { title?: string; status?: "active" | "archived" }) =>
    request<ConversationSummary>(`/conversations/${enc(id)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteConversation: (id: string) =>
    request<void>(`/conversations/${enc(id)}`, { method: "DELETE" }),
  games: () => request<{ games: GameDefinition[] }>("/games"),
  startGame: (gameId: string, conversationId: string) =>
    request<GameSession>(`/games/${enc(gameId)}/sessions`, {
      method: "POST",
      body: JSON.stringify({ conversation_id: conversationId, preferences: {} }),
    }),
  gameSession: (sessionId: string) => request<GameSession>(`/game-sessions/${enc(sessionId)}`),
  gameAction: (sessionId: string, action: GameAction) =>
    request<GameSession>(`/game-sessions/${enc(sessionId)}/actions`, {
      method: "POST",
      body: JSON.stringify({ action }),
    }),
  memories: () => request<MemoryList>("/users/me/memories"),
  setMemoryEnabled: (enabled: boolean) =>
    request<{ memory_enabled: boolean }>("/users/me/memory-settings", {
      method: "PUT",
      body: JSON.stringify({ memory_enabled: enabled }),
    }),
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
  transcribe: (audio: Blob, language: string) => {
    const form = new FormData();
    const ext = audio.type.includes("mp4") ? "m4a" : audio.type.includes("ogg") ? "ogg" : "webm";
    form.append("audio", audio, `voice.${ext}`);
    form.append("language", language);
    return request<SpeechTranscript>("/speech/transcribe", { method: "POST", body: form });
  },
  // recent_history is intentionally not sent: the backend reads stored history.
  sendMessage: (conversationId: string, message: string, interaction?: ChatInteraction) =>
    request<ChatResponse>("/chat", {
      method: "POST",
      body: JSON.stringify({ conversation_id: conversationId, message, ...(interaction ? { interaction } : {}) }),
    }),
  savePersona: (values: Record<string, PersonaFieldValue>) =>
    request<{ values: Record<string, PersonaFieldValue> }>("/users/me/persona", {
      method: "PUT",
      body: JSON.stringify({ values }),
    }),
  profileSchema: () => request<ProfileSchema>("/user-profile/schema"),
  /** null until the user first saves their profile. */
  profile: () => request<UserProfile | null>("/users/me/profile"),
  saveProfile: (values: Record<string, ProfileFieldValue>) =>
    request<UserProfile>("/users/me/profile", {
      method: "PUT",
      body: JSON.stringify({ values }),
    }),
};
