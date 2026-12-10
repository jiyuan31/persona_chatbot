import type { TopicKey } from "./topics";
// Mirrors backend/schemas.py. Fields are additive; never rename them.

export type ConversationStatus = "active" | "completed" | "archived";

export interface ConversationSummary {
  id: string;
  /** Null until the user renames it; see displayTitle in lib/titles.ts. */
  title: string | null;
  /** Always null: message text is never shown in the conversation list. */
  preview: string | null;
  updated_at: string;
  message_count: number;
  status: ConversationStatus;
  created_at: string | null;
  last_message_at: string | null;
  privacy_mode?: PrivacyMode;
  /** Private sessions only: when the server deletes it permanently. */
  expires_at?: string | null;
  session_type?: SessionType;
  /** "care": started with "Help caring for someone" (caregiver mode). */
  focus?: ConversationFocus;
  /** The saved Journal summary the user chose to use as background, if any. */
  context_entry?: { id: string; title: string | null } | null;
  /** The album photo it was started from ("Talk about this photo"). */
  context_photo?: { id: string; title: string | null } | null;
}

/** Who a conversation is mainly about: the user, or the person they care for. */
export type ConversationFocus = "self" | "care";

/** POST /conversations: the saved opening greeting, when one was asked for. */
export interface CreatedConversation extends ConversationSummary {
  greeting_message?: ChatMessage | null;
}

/** Inputs for the opening greeting (backend/conversation/greeting.py). */
export interface GreetingOptions {
  local_hour: number;
  variant: number;
  /** Ask "How are you doing today?" with mood buttons under it (at most once a day, lib/moodGreeting.ts). */
  ask_mood?: boolean;
  /** "Or talk freely about…": the greeting asks about this topic (lib/topics.ts). */
  topic?: TopicKey | null;
}

/** Where a mood button was: under a caregiver check-in, under the greeting, or on a daily check-in card (lib/moodGreeting.ts). */
export type MoodSource = "check_in" | "greeting" | "welcome_back" | "new_conversation";

/** One noted mood (backend/mood/routes.py): what the user chose, and what was guessed. */
export interface MoodEntry {
  id: string;
  conversation_id: string;
  conversation_title: string | null;
  created_at: string;
  chosen: CheckInMood | null;
  chosen_source: "check_in" | "greeting" | "correction" | null;
  /** The assistant's guess (positive, neutral, worried, sad, frustrated, tired, angry, uncertain). */
  guessed: string | null;
  user_words: string | null;
}

export interface MoodHistory {
  entries: MoodEntry[];
}

/** A score band's colour: fine, some strain, or worth support. */
export type QuestionnaireTone = "good" | "mild" | "concern";

/** One scored questionnaire (backend/wellbeing/routes.py ResponseView). */
export interface QuestionnaireResult {
  id: string;
  questionnaire: string;
  created_at: string;
  total: number;
  subscores: Record<string, number>;
  band: string;
  /** "Little", "Some", "Feeling lonely"…: a plain label, never a clinical one. */
  band_label: string;
  /** The result as it reads on its own: "Some low mood", "A fair amount of worry", "Feeling lonely". */
  name: string;
  tone: QuestionnaireTone;
  /** What the answers suggest, in plain words; never a diagnosis. */
  summary: string;
  /** Show where support can be found. */
  support: boolean;
  /** A questionnaire worth offering next (GAD-7 after worried PHQ-4 answers). */
  follow_up: string | null;
  /** Items that stood out (unmet caregiver needs). */
  highlights: string[];
}

export interface Questionnaire {
  id: string;
  title: string;
  about: string;
  sections: { prompt: string; items: string[] }[];
  options: { label: string; value: number }[];
  /** Days between suggested check-ins; null for a follow-up. */
  every_days: number | null;
  citation: string;
  follow_up_only: boolean;
  /** About how long it takes. */
  minutes: number;
  score_min: number;
  score_max: number;
  /** Score bands for the meter; `low`/`high` null when a band comes from single items. */
  bands: { key: string; label: string; tone: QuestionnaireTone; low: number | null; high: number | null }[];
  last: QuestionnaireResult | null;
  due: boolean;
  next_due: string | null;
}

export interface WellbeingOverview {
  questionnaires: Questionnaire[];
}

/** What the user chose to do: talk freely, reflect (journal), ask, or plan a small step. */
export type SessionType = "talk" | "journal" | "information" | "plan";

export interface JournalSummary {
  title: string;
  summary: string;
}

export interface JournalEntry {
  id: string;
  conversation_id: string | null;
  kind: "summary" | "entry";
  title: string | null;
  summary: string | null;
  transcript: string | null;
  created_at: string;
}

/** A fact picked out of a saved summary or today's part of a conversation, to tick. */
export interface SummaryMemorySuggestion {
  key: string;
  memory_type: string;
  value: string;
  subject: "self" | "care_recipient";
  /** Plans only: kept this many days from today, then dropped. */
  expires_in_days: number | null;
}

/** "ephemeral" is a private session: never in history, deleted when it ends. */
export type PrivacyMode = "saved" | "ephemeral";

export interface AuthConfig {
  /** Sign-in with a provider (Google) is set up on this server. */
  account_login_enabled: boolean;
  account_login_error?: string | null;
  /** The sign-in provider's name ("Google"), when the server knows it. */
  account_login_provider?: string | null;
  /** A username and password (the Welcome screen, Account). */
  password_login_enabled?: boolean;
  guest_session_days?: number;
  guest_data_retention_days: number;
  private_session_retention_hours?: number;
}

export interface SessionUser {
  id: string;
  account_type: "guest" | "account";
  display_name: string | null;
  /** Set for an account that logs in with a username and password. */
  username?: string | null;
}

/** Where a sign-in was started, for counting (backend/auth/report.py): the
    Welcome screen, the Account page, or Account reached from the note after a
    guest's first save (components/AccountHint). */
export type SignInSource = "welcome" | "account" | "hint";

/** From the BFF poll route; the account token itself never reaches the browser. */
export type LoginPollStatus =
  | "pending"
  | "processing"
  | "completed"
  | "expired"
  | "failed"
  | "consumed"
  | "merge_failed";

export interface ConversationList {
  conversations: ConversationSummary[];
  next_offset: number | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  created_at: string;
  metadata: MessageMetadata;
  /** The user's rating of an assistant reply (backend/feedback). */
  feedback?: MessageFeedback | null;
}

/** Why a reply was not helpful (backend/feedback/schemas.py). */
export type FeedbackReason =
  | "not_helpful"
  | "repeated"
  | "too_long"
  | "unwanted_advice"
  | "misunderstood"
  | "health_info_wrong"
  | "other";

export interface MessageFeedback {
  rating: 1 | -1;
  reasons: FeedbackReason[];
  comment: string | null;
  updated_at?: string | null;
}

/** A problem or suggestion about the app, from Send feedback (backend/feedback/schemas.py). */
export type AppFeedbackKind = "problem" | "suggestion";
export type AppFeedbackArea =
  | "conversations"
  | "memories"
  | "reminders"
  | "games"
  | "groups"
  | "summaries"
  | "settings"
  | "text_and_voice"
  | "account"
  | "other";

export interface AppFeedback {
  id: string;
  kind: AppFeedbackKind;
  area: AppFeedbackArea | null;
  message: string;
  /** Pictures sent with it, shown from /users/me/feedback/images/{id}. */
  images: { id: string }[];
  created_at: string;
}

/** Reply controls under the assistant's message (backend/gmmar/initiative.py). */
export type ChatInteraction = "keep_talking" | "suggestions" | "pause";

/** A mood button under a caregiver check-in question (backend/gmmar/caregiving.py, CHECK_IN_MOODS). */
export type CheckInMood = "okay" | "tired" | "struggling";

/** A photo in the Photo album (backend/photos/routes.py); the picture is at api.photoImageUrl(id). */
export interface UserPhoto {
  id: string;
  title: string;
  /** When it was taken, as the user put it ("Summer 1975"). */
  taken: string | null;
  story: string | null;
  width: number | null;
  height: number | null;
  created_at: string;
  updated_at: string;
}

/** The words of a photo, as typed. */
export interface PhotoWords {
  title: string;
  taken: string;
  story: string;
}

/** The Mood check-in's six feelings (backend/mood/check_ins.py; lib/checkIn.ts). */
export type CheckInFeeling = "happy" | "okay" | "tired" | "worried" | "sad" | "lonely";

/** One Mood check-in: how the user said they felt, and their note. */
export interface MoodCheckIn {
  id: string;
  feeling: CheckInFeeling;
  note: string | null;
  created_at: string;
}

/** "How often should I ask how you're doing?" (backend/memory/models.py, CheckInFrequency). */
export type CheckInFrequency = "daily" | "few_times_a_week" | "on_request";

/** An approved source a reply relied on (backend/knowledge/models.py). */
export interface KnowledgeCitation {
  source_id: string;
  title: string;
  publisher: string;
  url: string;
  reviewed_at?: string | null;
}

/** How well a reply is backed by approved sources (backend/knowledge/grounding.py). */
export type Grounding = "none" | "sourced" | "partial" | "unsourced";

export interface MessageMetadata {
  safety_level?: "none" | "caution" | "urgent" | "emergency" | string;
  /** The assistant's opening message, sent before the user typed. */
  greeting?: boolean;
  /** The greeting of a conversation started on a topic (lib/topics.ts). */
  topic?: string;
  grounding?: Grounding;
  citations?: KnowledgeCitation[];
  not_covered?: string;
  personal_health_question?: boolean;
  interaction?: ChatInteraction;
  question_policy?: string;
  gmmar_stage?: string | null;
  activity?: unknown;
  pending?: boolean;
  failed?: boolean;
  /** A reply still being written (client only). */
  streaming?: boolean;
  /** Caregiver mode: who the turn was about. */
  subject?: "self" | "care_recipient" | "both" | "unclear";
  /** Caregiver mode: the reply asked ("question") or noted ("statement") how the user is doing. */
  caregiver_check_in?: "question" | "statement";
  /** On a user message: the check-in mood button pressed. */
  check_in_mood?: CheckInMood;
  /** On a user message: "greeting" when that button was under the greeting. */
  mood_source?: MoodSource;
  /** On a greeting: it asked how the user is, with mood buttons under it. */
  asks_mood?: boolean;
  /** On the reply to it: that mood, kept while mood tracking is on. */
  self_reported_mood?: CheckInMood;
  /** A "Find a group" card under the reply (backend/community/offer.py). */
  group_offer?: GroupOfferKind;
  /** "Set this reminder?" card under the reply (backend/reminders/policy.py). */
  reminder_proposal?: ReminderProposal;
  /** The weather the reply used (backend/weather): its place, source and time. */
  weather?: WeatherUsed;
}

export interface WeatherUsed {
  /** "Bethlehem, Pennsylvania": also shows which place was found. */
  place: string;
  source: string;
  /** "9:00 am", the place's own time. */
  checked_at: string;
}

// Mirrors backend/reminders/models.py.
export type ReminderKind = "appointment" | "medication" | "activity" | "check_in" | "custom";
export type ReminderRepeat = "none" | "daily" | "weekly";

export interface Reminder {
  id: string;
  kind: ReminderKind;
  title: string;
  notes: string | null;
  repeat: ReminderRepeat;
  /** Weekly reminders: 0 = Monday ... 6 = Sunday. */
  days_of_week: number[];
  /** "HH:MM" in `timezone`. */
  time_of_day: string;
  /** The user's local date the reminder starts on (YYYY-MM-DD). */
  start_date: string;
  timezone: string;
  next_due_at: string | null;
  status: "active" | "paused" | "done";
  source: "settings_form" | "chat";
}

/** What the Reminders form sends; also used to confirm a proposal from chat. */
export interface ReminderInput {
  kind: ReminderKind;
  title: string;
  notes?: string | null;
  repeat: ReminderRepeat;
  days_of_week: number[];
  time_of_day: string;
  start_date?: string | null;
  timezone: string;
}

/** A reminder offered in chat; nothing is saved until the user confirms. */
export interface ReminderProposal {
  state: "pending" | "accepted" | "dismissed";
  kind: ReminderKind;
  title: string;
  repeat: ReminderRepeat;
  days_of_week: number[];
  time_of_day: string;
  start_date: string;
  timezone: string;
  reminder_id?: string;
}

/** A reminder waiting for Done / Snooze / Skip. */
export interface DueReminder {
  delivery_id: string;
  reminder_id: string;
  kind: ReminderKind;
  title: string;
  notes: string | null;
  time_of_day: string;
  due_at: string;
  sent_at: string;
  /** The one gentle repeat of an unanswered reminder. */
  follow_up: boolean;
}

/** Whether the server sends Web Push, and the key to subscribe with. */
export interface PushConfig {
  available: boolean;
  public_key: string | null;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ChatMessage[];
  has_older_messages: boolean;
}

export interface MessagesPage {
  messages: ChatMessage[];
  has_older_messages: boolean;
}

// Who a memory is about: the user, or (caregivers only) the person they
// care for. Older responses have no subject; that means "self".
export type MemorySubject = "self" | "care_recipient";

export interface MemoryCandidate {
  id: string;
  memory_type: string;
  value: string;
  subject?: MemorySubject;
}

// Mirrors backend/games/core/models.py.
export interface GameLevel {
  id: string;
  label: string;
  description: string;
  preferences: Record<string, unknown>;
  /** An icon for the level's button, by name from components/MenuIcons.tsx. */
  icon?: string | null;
}

export interface GameDefinition {
  id: string;
  title: string;
  description: string;
  instructions: string;
  estimated_minutes: number;
  icon_url: string | null;
  enabled: boolean;
  /** Difficulty choices; absent from older backends, empty when the game has none. */
  levels?: GameLevel[];
  /** The line above the levels when they are not difficulties ("Choose how to play:"). */
  levels_prompt?: string | null;
}

export type GameStatus = "active" | "paused" | "completed" | "cancelled";

export interface GameOption {
  id: string;
  label: string;
  description: string | null;
  image_url: string | null;
  /** A picture card's state, for how it is drawn; absent from older backends. */
  state?: "face_down" | "selected" | "mismatch" | "matched" | "hint" | "done" | null;
  /** Shown but not choosable (a board square already taken). */
  disabled?: boolean;
  /** A few words where room is short, such as on a label ("2 Nov"). */
  caption?: string | null;
}

/** One season's sticker album (backend/games/core/collection.py). */
export interface StickerAlbum {
  /** "2026-q4" */
  id: string;
  year: number;
  quarter: number;
  season: "winter" | "spring" | "summer" | "autumn";
  title: string;
  /** "October to December" */
  months: string;
  total: number;
  /** The album's first sticker, or the season's picture before any. */
  cover_url: string;
  stickers: { id: string; label: string; image_url: string; earned_on: string }[];
}

/** The sticker albums: this season's, the shelf by year, and what is still to come this year. */
export interface GameCollection {
  today: string;
  /** Today's one new sticker is already earned. */
  today_earned: boolean;
  /** The id of this season's album. */
  current: string;
  /** Every album with stickers, and this season's, newest first. */
  albums: StickerAlbum[];
  /** This year's later albums, not started yet. */
  coming: { id: string; year: number; quarter: number; season: string; title: string; starts: string }[];
  anniversary: { id: string; label: string; image_url: string } | null;
  started_on: string | null;
  /** Any sticker at all yet (nothing is shown before the first). */
  has_any: boolean;
}

/** A best score: `key` is the level or topic ("" for a game without levels). */
export interface GameBest {
  game_id: string;
  key: string;
  right: number;
  total: number;
}

export interface GameView {
  type: "message" | "choice" | "text_input" | "image_choice" | "card_grid" | "board" | "summary";
  title: string | null;
  message: string;
  options: GameOption[];
  image_url: string | null;
  image_alt: string | null;
  /** Pictures drawn over image_url, the same size (My Garden's greenfly or ladybird). */
  image_layers?: string[];
  /** A scene behind image_url (My Garden's windowsill, its sky by the time of day). */
  image_backdrop?: string | null;
  input_placeholder: string | null;
  /** Show a multi-line answer box; absent from older backends. */
  input_multiline?: boolean;
  /** Questions to ask about the picture, for someone playing alongside (Memory Lane's pictures). */
  talking_points?: string[];
  /** A row of pictures shown with the question, each with its word: a pattern to continue. */
  sequence?: GameOption[];
  /** Needs shown as rows of dots (My Garden). */
  meters?: {
    label: string;
    value: number;
    max: number;
    colour?: string | null;
    low?: boolean;
    /** A small picture before the label (the button that fills it). */
    icon_url?: string | null;
    /** How it is, in a word after the dots ("Plenty", "Just enough"). */
    word?: string | null;
  }[];
  /** An ongoing game (My Garden): "Done for today" instead of pause and end. */
  ongoing?: boolean;
  /** Things kept from earlier play, as small pictures with names (My Garden's picked flowers). */
  shelf?: GameOption[];
  shelf_title?: string | null;
  /** What the shelf will hold, said while it is empty. */
  shelf_empty?: string | null;
  /** A scene to stand the shelf's things in (My Garden's greenhouse), eight to a page. */
  shelf_scene?: string | null;
  /** Short effects to play over the picture, one after another ("water", "bloom:#d63c3c"). */
  effects?: string[];
  /** Changes whenever the effects are new: each set plays once. */
  effect_key?: number | null;
  /** A board view's width in squares; its options are the squares, row by row. */
  board_columns?: number | null;
  /** Things to find (a word search's words), each "matched" once found. */
  checklist?: GameOption[];
  /** A short line with the checklist: which ways the words run. */
  checklist_note?: string | null;
  can_skip: boolean;
  can_pause: boolean;
  can_end: boolean;
  /** Offer "Give me a hint"; absent from older backends. */
  can_hint?: boolean;
  progress_text: string | null;
  /** The same progress as numbers, for the dots: how many done, out of how many. Absent from older backends. */
  progress_done?: number | null;
  progress_total?: number | null;
  /** End screen only: one mark per question reached, true for a right answer. */
  result_marks?: boolean[] | null;
  /** On a finished game's summary: the player made no mistakes. */
  perfect_score?: boolean;
  /** On an end screen: this game beat the player's earlier best at this level. */
  personal_best?: boolean;
  /** On an end screen: the sticker this game earned for the collection. */
  new_sticker?: GameOption | null;
  /** On an end screen when no sticker came: today's is already earned, or the album is full. */
  sticker_note?: string | null;
  /** The last move's result, shown apart from the next question; absent from older backends. */
  feedback?: string | null;
  /** True: a right answer (a tick). False or null: not right, or neither (a skip). */
  feedback_correct?: boolean | null;
}

export interface GameSession {
  session_id: string;
  game_id: string;
  status: GameStatus;
  view: GameView;
  safety_message: string | null;
}

export type GameAction =
  | { type: "choose"; option_id: string }
  | { type: "submit_text"; text: string }
  | { type: "skip" | "hint" | "pause" | "resume" | "end" };

export interface MemorySettings {
  memory_enabled: boolean;
  mood_tracking_enabled: boolean;
  check_in_frequency?: CheckInFrequency;
}

export interface MemoryList {
  memory_enabled: boolean;
  /** Whether the user's mood on each message is recorded ("Track my mood"). */
  mood_tracking_enabled: boolean;
  /** How often the app asks how the user is (daily question, caregiver check-in). */
  check_in_frequency?: CheckInFrequency;
  memories: MemoryCandidate[];
}

export interface ChatResponse {
  message: string;
  needs_escalation: boolean;
  question_policy?: string | null;
  safety_level: string;
  citations?: KnowledgeCitation[];
  grounding?: Grounding;
  not_covered?: string | null;
  personal_health_question?: boolean;
  group_offer?: GroupOfferKind | null;
  memory_candidates: MemoryCandidate[];
  /** Saved this turn because the user asked ("Can you remember that...?"). */
  saved_memories?: MemoryCandidate[];
  activity: unknown;
  conversation_id: string | null;
  conversation_title: string | null;
  user_message: ChatMessage | null;
  assistant_message: ChatMessage | null;
}

export interface OnboardingStatus {
  completed: boolean;
  persona: { values?: Record<string, unknown> } | null;
  avatar: {
    source?: "catalog" | "none";
    display_name?: string;
    thumbnail_url?: string | null;
    portrait_url?: string | null;
    configuration?: { catalog_avatar_id?: string };
    /** The picture's look, for a read-aloud voice that matches it. */
    presentation?: "female" | "male" | null;
  } | null;
}

export type PersonaFieldValue = string | boolean;

export interface PersonaField {
  key: string;
  field_type: "text" | "choice" | "boolean";
  default: PersonaFieldValue;
  question: string;
  instruction: string | null;
  required: boolean;
  min_length: number | null;
  max_length: number | null;
  /** What the user says in the sample exchange each option's ``example`` answers. */
  example_message?: string | null;
  options: { value: PersonaFieldValue; label: string; description: string | null; example?: string | null }[];
}

export interface PersonaSchema {
  title: string;
  introduction: string;
  fields: PersonaField[];
  defaults: Record<string, PersonaFieldValue>;
}

export interface CatalogAvatar {
  id: string;
  /** Pictures sharing a pair_id share a persona (description and speaking style). */
  pair_id?: string;
  label: string;
  description: string;
  alt_text: string;
  enabled: boolean;
  persona_defaults: Record<string, PersonaFieldValue>;
  /** The whole picture, for the picker (backend/avatar/catalog.py). */
  portrait_url?: string | null;
  /** The face alone, for the small picture beside each reply. */
  thumbnail_url: string | null;
}

export interface AvatarCatalog {
  title: string;
  instruction: string;
  avatars: CatalogAvatar[];
  allow_no_avatar: boolean;
}

export interface AccessibilityValues {
  font_size?: "normal" | "large" | "extra_large";
  high_contrast?: boolean;
  voice_input_enabled?: boolean;
  confirm_voice_transcript?: boolean;
  /** Read new replies aloud and show a Listen button (lib/speech.ts). */
  spoken_responses_enabled?: boolean;
  speech_rate?: "very_slow" | "slow" | "normal";
}

/** /accessibility/schema: the settings, in the same shape as persona fields. */
export interface AccessibilitySchema {
  title: string;
  introduction: string;
  fields: PersonaField[];
  defaults: AccessibilityValues;
}

export interface SpeechTranscript {
  text: string;
  language: string;
  /** Decided by the backend (user setting + medication/emergency words). */
  requires_confirmation: boolean;
}

// Mirrors backend/user_profile/definition.py (/user-profile/schema).
export type ProfileFieldValue = string | string[];

export interface ProfileField {
  key: string;
  field_type: "text" | "single_choice" | "multiple_choice";
  default: ProfileFieldValue;
  question: string;
  instruction: string | null;
  required: boolean;
  sensitive: boolean;
  include_in_onboarding: boolean;
  /** `description`: a line shown under the answer (what it turns on). */
  options: { value: string; label: string; prompt_value: string | null; description?: string | null }[];
  max_length: number | null;
  maximum_selections: number | null;
  /** A single choice with many options (countries): shown as a drop-down list. */
  long_list?: boolean;
  /** Only ask this field when `field` currently has one of `values`. */
  show_if: { field: string; values: string[] } | null;
}

export interface ProfileSchema {
  title: string;
  introduction: string;
  fields: ProfileField[];
  defaults: Record<string, ProfileFieldValue>;
}

export interface UserProfile {
  id: string;
  version: number;
  values: Record<string, ProfileFieldValue>;
  onboarding_completed: boolean;
  /** After a save: the city with a near-miss place name corrected ("Did you mean Bethlehem?"). */
  city_suggestion?: string | null;
}

/** "Find a group": a reviewed group run by another organization (backend/community/models.py). */
export type GroupFormat = "in_person" | "phone" | "online" | "forum";
export type GroupOfferKind = "asked" | "lonely";

export interface CommunityGroup {
  id: string;
  name: string;
  organization: string;
  description: string;
  formats: GroupFormat[];
  topics: string[];
  cost: "free" | "low_cost" | "varies";
  how_to_join: string;
  phone?: string | null;
  website: string;
  area: string;
  hours?: string | null;
  eligibility?: string | null;
  reviewed_at?: string | null;
  /** Where it goes on Support and resources (group_section in backend/community/models.py). */
  section?: "support" | "practical" | "community";
  /** Serves only the area in the user's profile (backend/community/local.py); listed first. */
  local?: boolean;
}

export interface CommunityGroupList {
  locale: string;
  groups: CommunityGroup[];
}

/** An approved article people can browse on Support and resources (backend/knowledge/browse.py). */
export interface BrowseArticle {
  id: string;
  title: string;
  publisher: string;
  source_url: string;
  section: "learn" | "respite";
  summary: string;
  reviewed_at?: string | null;
}

export interface BrowseArticleList {
  locale: string;
  articles: BrowseArticle[];
}
