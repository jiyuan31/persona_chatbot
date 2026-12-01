"use client";

import { LoadingLine } from "./LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useAccessibilityValues } from "@/hooks/useAccessibility";
import { useConversation, useConversations } from "@/hooks/useConversations";
import { continueCandidate } from "@/lib/continueConversation";
import { formatWhen } from "@/lib/dates";
import { clearNewConversationRequest, newConversationRequested } from "@/lib/newConversation";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { useSendMessage, useSendingIds } from "@/hooks/useSendMessage";
import { useSmoothText } from "@/hooks/useSmoothText";
import { useSpeakingId, useSpeechSupport } from "@/hooks/useSpeech";
import { endPrivateSession } from "@/hooks/usePrivateSession";
import { isVoiceSupported } from "@/hooks/useVoiceRecorder";
import { getActiveGame } from "@/lib/activeGame";
import { api, ApiError } from "@/lib/api";
import { writeDraft } from "@/lib/drafts";
import { editableMessageId } from "@/lib/editing";
import { setLastOpened } from "@/lib/lastOpened";
import { keys } from "@/lib/queryKeys";
import { plainText, profileVoiceLanguage, speak, speechRate, stopSpeaking } from "@/lib/speech";
import { asksHowCaregiverIs, conversationAboutLabel, isCaregiver } from "@/lib/caregiving";
import { chatSafetyNote, chatSafetyNoteShort } from "@/lib/safetyNote";
import {
  checkInCard,
  checkInCardQuestion,
  markMoodGreetingShown,
  moodGreetingDue,
  rememberCheckInFrequency,
} from "@/lib/moodGreeting";
import type {
  ChatInteraction,
  ChatMessage,
  CheckInMood,
  ConversationDetail,
  ConversationFocus,
  GreetingOptions,
  MoodSource,
  PrivacyMode,
  SessionType,
} from "@/lib/types";
import { displayTitle } from "@/lib/titles";
import { unstartedTitle } from "@/lib/panelTitle";
import { GamePanel } from "./GamePanel";
import { LiveAnnouncer } from "./LiveAnnouncer";
import { describeSources, earlierNotes } from "@/lib/grounding";
import { MemoryOffers } from "./MemoryOffers";
import { MenuIcon } from "./MenuIcons";
import { MessageBubble } from "./MessageBubble";
import { MessageComposer } from "./MessageComposer";
import { JournalSummaryCard } from "./JournalSummaryCard";
import { PrivacyBanner } from "./PrivacyMode";
import { defaultPrivacyMode, privacySwitch } from "@/lib/privacy";
import { isAdviceReply, MoodChips, PlayGameButton, ReplyControls } from "./ReplyControls";
import { PurposeChoice, SESSION_LABELS } from "./SessionStart";
import { CheckInPrompt } from "./CheckInPrompt";
import { BackLink } from "./BackLink";
import { ReportProblem } from "./ReportProblem";
import { ThinkingBubble } from "./ThinkingBubble";

const NEAR_BOTTOM_PX = 120;

// Not crypto.randomUUID(): it exists only on HTTPS or localhost, so Send
// would throw when a phone opens the app at http://<LAN IP>:3000.
const tempId = () => `temp-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;

const GAME_COMMANDS = new Set(["games", "play a game", "play games"]);
const RESUME_COMMANDS = new Set(["resume game", "continue game"]);
const normalizeCommand = (text: string) =>
  text.toLowerCase().replace(/^\/+/, "").replace(/[^\p{L}\p{N}_\s]/gu, " ").split(/\s+/).filter(Boolean).join(" ");

/** `conversationId === null` is the empty "new conversation" screen (created lazily on first send). */
export function ChatPanel({
  conversationId: openedId,
  contextEntryId = null,
}: {
  conversationId: string | null;
  /** New conversations only: a saved Journal summary to start from. */
  contextEntryId?: string | null;
}) {
  const qc = useQueryClient();
  const router = useRouter();
  // A conversation started here by the first message (or a game). The panel
  // keeps going with it rather than navigating to /chat/<id>: that swapped in
  // another page, so the first send looked like a page refresh.
  const [createdId, setCreatedId] = useState<string | null>(null);
  const conversationId = openedId ?? createdId;
  const detail = useConversation(conversationId ?? undefined);
  // Coming back to the start screen: offer the recent conversation first
  // ("Continue … · Yesterday"). Not after a "New conversation" click, which
  // already asked for something new, and not when starting from a summary.
  const [askedForNew] = useState(() => openedId === null && newConversationRequested());
  useEffect(() => {
    if (openedId === null) clearNewConversationRequest();
  }, [openedId]);
  const offerContinue = openedId === null && !askedForNew && !contextEntryId;
  const recent = useConversations("active", "", offerContinue);
  const resumeRow = offerContinue
    ? continueCandidate((recent.data?.pages ?? []).flatMap((p) => p.conversations))
    : null;
  const resume = resumeRow
    ? {
        href: `/chat/${resumeRow.id}`,
        title: displayTitle(resumeRow),
        when: formatWhen(resumeRow.last_message_at ?? resumeRow.updated_at),
      }
    : undefined;
  const send = useSendMessage();
  const sendingIds = useSendingIds();
  const [notice, setNotice] = useState<string | null>(null);
  const [composerKey, setComposerKey] = useState(0);
  const [announcement, setAnnouncement] = useState("");
  const [loadingOlder, setLoadingOlder] = useState(false);

  const onboarding = useQuery({ queryKey: keys.onboarding, queryFn: api.onboarding, staleTime: 5 * 60_000 });
  const assistantName = String(
    (onboarding.data?.persona as { values?: { display_name?: string } } | null)?.values?.display_name ??
      onboarding.data?.avatar?.display_name ??
      "Assistant",
  );
  const avatarUrl = onboarding.data?.avatar?.thumbnail_url ?? onboarding.data?.avatar?.portrait_url;

  const data = detail.data;

  // A new conversation starts with: what would you like to do?
  const [chosenPurpose, setChosenPurpose] = useState<SessionType | null>(null);
  // ...then it is saved, or a private session. No separate step: it starts in
  // its default mode (lib/privacy.ts), which the banner by the message box can
  // switch until the first message is sent.
  const [modeOverride, setModeOverride] = useState<PrivacyMode | null>(null);
  const chosenMode: PrivacyMode | null =
    chosenPurpose === null ? null : (modeOverride ?? defaultPrivacyMode(chosenPurpose));
  const mode: PrivacyMode | null = conversationId === null ? chosenMode : (data?.privacy_mode ?? (data ? "saved" : null));
  const isPrivate = mode === "ephemeral";
  const sessionType: SessionType = conversationId === null ? (chosenPurpose ?? "talk") : (data?.session_type ?? "talk");
  // Caregivers can start with "Help caring for someone" (focus "care").
  const [chosenFocus, setChosenFocus] = useState<ConversationFocus>("self");
  const focus: ConversationFocus = conversationId === null ? chosenFocus : (data?.focus ?? "self");
  const profile = useQuery({ queryKey: keys.profile, queryFn: api.profile, staleTime: 5 * 60_000 });
  const caregiver = isCaregiver(profile.data?.values);
  // The assistant greets first. The same options preview the greeting on the
  // empty screen and save it as the first message when the conversation is created.
  const [baseGreeting] = useState<GreetingOptions>(() => ({
    local_hour: new Date().getHours(),
    variant: Math.floor(Math.random() * 1000),
    // The first new conversation of the day asks how the user is, with mood
    // buttons; the server only does so for "Talk freely" (greeting.py).
    ask_mood: moodGreetingDue(),
  }));
  // Never in a private session: its mood is not noted (PrivacyMode), so the
  // day's question is kept for a saved conversation, where the answer counts.
  const greetingOptions = useMemo<GreetingOptions>(
    () => ({ ...baseGreeting, ask_mood: baseGreeting.ask_mood && chosenMode !== "ephemeral" }),
    [baseGreeting, chosenMode],
  );

  // Voice input: allowed by the user's settings and possible in this browser.
  const accessibility = useAccessibilityValues();
  const [voiceSupported, setVoiceSupported] = useState(false);
  useEffect(() => setVoiceSupported(isVoiceSupported()), []);
  const voiceLanguage =
    voiceSupported && accessibility.data && accessibility.data.voice_input_enabled !== false
      ? (accessibility.data.language ?? "en-US")
      : null;

  // Spoken replies (Text and voice settings): new replies are read aloud and
  // each reply gets a Listen button, in the browser's own voices.
  // Replies are written in the profile language, so that is the fallback voice
  // (the voice also follows the text itself, e.g. after asking to switch).
  const speechLanguage = profileVoiceLanguage(profile.data?.values?.language);
  const { supported: speechSupported } = useSpeechSupport(speechLanguage);
  const spokenReplies = speechSupported && accessibility.data?.spoken_responses_enabled === true;
  const speakingId = useSpeakingId();
  const speechRateSetting = accessibility.data?.speech_rate;
  // The voice sounds like the assistant's picture, when there is one.
  const voicePresentation = onboarding.data?.avatar?.presentation ?? null;
  const readAloud = useCallback(
    (m: ChatMessage) =>
      speak(m.id, m.content, { rate: speechRate(speechRateSetting), language: speechLanguage, presentation: voicePresentation }),
    [speechRateSetting, speechLanguage, voicePresentation],
  );
  const speechFor = (m: ChatMessage) =>
    spokenReplies
      ? {
          speaking: speakingId === m.id,
          onToggle: (message: ChatMessage) => (speakingId === message.id ? stopSpeaking() : readAloud(message)),
        }
      : undefined;
  // Leaving the conversation (or the chat) ends what is being read.
  useEffect(() => stopSpeaking, [conversationId]);
  const sending = conversationId !== null && sendingIds.includes(conversationId);

  // Editing: only the user's last typed message, once it is saved and its
  // reply has arrived. Reply-control presses ("Pause here") are not editable.
  const [editing, setEditing] = useState<ChatMessage | null>(null);
  const lastUserMessage = data ? [...data.messages].reverse().find((m) => m.role === "user") : undefined;
  const editableId =
    conversationId !== null && data
      ? editableMessageId(data.messages, { busy: sending })
      : null;
  // Another message was sent meanwhile (e.g. a reply control): stop editing.
  useEffect(() => {
    if (editing && !sending && lastUserMessage?.id !== editing.id) setEditing(null);
  }, [editing, sending, lastUserMessage?.id]);

  const heading = useRef<HTMLHeadingElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const lastAssistantId = useRef<string | null | undefined>(undefined);

  // --- selection side effects -------------------------------------------------
  // Private sessions are never remembered as "last opened".
  useEffect(() => {
    if (conversationId && data && data.privacy_mode !== "ephemeral") setLastOpened(conversationId);
  }, [conversationId, data]);

  useEffect(() => {
    const err = detail.error as ApiError | null;
    if (err?.status === 404) {
      setLastOpened(null);
    }
  }, [detail.error]);

  // Focus the heading once per switch; announce which conversation opened.
  // A conversation just started here by sending is not a switch: the user is
  // mid-conversation, so the message box keeps focus and nothing is announced.
  const announcedOpen = useRef(false);
  useEffect(() => {
    if (!data || announcedOpen.current) return;
    announcedOpen.current = true;
    if (conversationId && qc.getQueryData(keys.justStarted(conversationId))) {
      qc.removeQueries({ queryKey: keys.justStarted(conversationId) });
      (document.getElementById("composer-input") ?? heading.current)?.focus();
      return;
    }
    heading.current?.focus();
    setAnnouncement(`Opened conversation: ${displayTitle(data)}`);
  }, [data, conversationId, qc]);

  // --- announce replies (never history) --------------------------------------
  useEffect(() => {
    if (!data) return;
    // A reply still being written is read out once, when it is final.
    const lastAssistant = [...data.messages].reverse().find((m) => m.role === "assistant" && !m.metadata?.streaming);
    if (lastAssistantId.current === undefined) {
      lastAssistantId.current = lastAssistant?.id ?? null; // baseline: existing history is not read out
      return;
    }
    if (lastAssistant && lastAssistant.id !== lastAssistantId.current) {
      lastAssistantId.current = lastAssistant.id;
      // Read out as shown: a caution given in full before comes out short.
      const shown = earlierNotes(data.messages)[data.messages.indexOf(lastAssistant)];
      const sources = describeSources(lastAssistant.metadata, shown);
      if (spokenReplies) {
        // Read aloud instead of announced, so the two do not talk over each other.
        readAloud(lastAssistant);
      } else {
        // Without markdown, so a screen reader does not say "asterisk asterisk".
        setAnnouncement(
          `${assistantName} replied: ${plainText(lastAssistant.content)}${sources ? ` ${sources.announcement}` : ""}`,
        );
      }
    }
  }, [data, assistantName, spokenReplies, readAloud]);

  // --- scrolling --------------------------------------------------------------
  const scrollToBottom = useCallback(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, []);

  const messageCount = data?.messages.length ?? 0;
  // The reply being written, if any; it grows without adding messages.
  const streamingReply = data?.messages.find((m) => m.metadata?.streaming);
  // Shown word by word at a steady pace rather than in the bursts it arrives
  // in (hooks/useSmoothText.ts). Where the device asks for less motion it is
  // not shown growing at all: the thinking bubble stays until the reply is whole.
  const reducedMotion = useReducedMotion();
  // A reply often arrives in a fraction of a second and its saved copy right
  // after, so the saved reply that replaces a streamed one carries on being
  // shown word by word from where the streamed text had got to.
  const wasStreaming = useRef(false);
  const finishingId = useRef<string | null>(null);
  const newest = data?.messages.at(-1);
  if (streamingReply) {
    wasStreaming.current = true;
    finishingId.current = null;
  } else if (wasStreaming.current) {
    wasStreaming.current = false;
    finishingId.current = newest?.role === "assistant" ? newest.id : null;
  }
  const finishing = !streamingReply && newest && newest.id === finishingId.current ? newest : undefined;
  const revealing = streamingReply ?? finishing;
  const shownReply = useSmoothText(revealing?.content ?? "", !reducedMotion);
  const showStreaming =
    !reducedMotion &&
    (streamingReply ? shownReply !== "" : finishing !== undefined && shownReply.length < finishing.content.length);
  // Caught up: the saved reply shows as usual, and the next one starts afresh.
  useEffect(() => {
    if (finishing && !showStreaming) finishingId.current = null;
  });
  const streamedLength = showStreaming ? shownReply.length : 0;
  const prepending = useRef(false);
  // Set from sending until the reply has been placed in view.
  const followingReply = useRef(false);
  // "What would you like to do?" is a menu read from the top: on a phone it
  // opened scrolled to the last option, the question and the first options
  // out of view. It opens at the top; once
  // the conversation begins, the latest message is followed again.
  const startScreen = conversationId === null && (chosenPurpose === null || chosenMode === null);
  const wasStartScreen = useRef(false);
  useLayoutEffect(() => {
    if (startScreen) {
      if (scroller.current) scroller.current.scrollTop = 0;
      wasStartScreen.current = true;
      return;
    }
    if (wasStartScreen.current) {
      wasStartScreen.current = false;
      nearBottom.current = true;
    }
    if (prepending.current) return; // keep position while older messages load
    // Scrolled up to read: stay put; the "Latest" button brings the reply into view.
    if (!nearBottom.current) return;
    if (sending) followingReply.current = true;
    const el = scroller.current;
    if (el && followingReply.current) {
      // A reply taller than the view is read from its start: stop following
      // the end once the reply's first line would scroll away.
      const bubbles = el.querySelectorAll<HTMLElement>(":scope > .bubble:not(.thinking-bubble)");
      const reply = bubbles[bubbles.length - 1];
      if (reply?.classList.contains("assistant")) {
        const replyTop = reply.offsetTop - 12;
        if (el.scrollHeight - el.clientHeight > replyTop) {
          followingReply.current = false;
          el.scrollTop = replyTop;
          nearBottom.current = false;
          return;
        }
      }
      if (!sending) followingReply.current = false;
    }
    scrollToBottom();
  }, [messageCount, sending, streamedLength, scrollToBottom, startScreen, chosenPurpose]);

  const onScroll = () => {
    const el = scroller.current;
    if (!el) return;
    nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX;
  };

  const loadOlder = async () => {
    if (!data || !conversationId || !data.messages.length || loadingOlder) return;
    const el = scroller.current;
    const before = el ? el.scrollHeight - el.scrollTop : 0;
    setLoadingOlder(true);
    prepending.current = true;
    try {
      const page = await api.olderMessages(conversationId, data.messages[0].id);
      qc.setQueryData<ConversationDetail>(
        keys.detail(conversationId),
        (d) => d && { ...d, messages: [...page.messages, ...d.messages], has_older_messages: page.has_older_messages },
      );
      requestAnimationFrame(() => {
        if (el) el.scrollTop = el.scrollHeight - before;
        prepending.current = false;
      });
    } catch {
      prepending.current = false;
      setNotice("We could not load earlier messages. Please try again.");
    } finally {
      setLoadingOlder(false);
    }
  };

  // --- sending ----------------------------------------------------------------
  const handleSendError = useCallback(
    (err: unknown) => {
      const e = err as ApiError;
      if (e?.code === "CONVERSATION_NOT_FOUND") {
        setLastOpened(null);
        router.replace("/chat");
      } else if (e?.code === "ONBOARDING_REQUIRED" || e?.code === "PERSONA_ONBOARDING_REQUIRED") {
        router.replace("/setup");
      } else if (e?.status === 429) {
        setNotice(
          e.retryAfter
            ? `Please wait a moment (about ${e.retryAfter} seconds) and try again.`
            : "Please wait a moment and try again.",
        );
      } else {
        setNotice("Your message could not be sent. You can try again.");
      }
    },
    [router],
  );

  // Lazy creation: the row exists only once there is a first message (or game).
  const createConversation = async ({ fromSend = false } = {}) => {
    const created = await api.createConversation(
      chosenMode ?? "saved",
      chosenPurpose ?? "talk",
      greetingOptions,
      chosenFocus,
      startFrom?.id ?? null,
    );
    const { greeting_message: greetingMessage, ...summary } = created;
    qc.setQueryData<ConversationDetail>(keys.detail(created.id), {
      ...summary,
      messages: greetingMessage ? [greetingMessage] : [],
      has_older_messages: false,
    });
    qc.invalidateQueries({ queryKey: keys.lists }); // show it in the sidebar right away
    // The day's mood question counts as asked only now that a conversation
    // started from it (a mood tap, a message or a game), not when it was
    // merely shown: leaving without answering keeps it for the next one.
    if (greetingAsksMood) markMoodGreetingShown();
    if (fromSend) qc.setQueryData(keys.justStarted(created.id), true); // keep typing focus (no "Opened" announcement)
    setCreatedId(created.id);
    // The address follows, for reload and sharing, without changing page.
    // Next.js keeps usePathname in step with it.
    window.history.replaceState(null, "", `/chat/${created.id}`);
    return created.id;
  };

  // --- games ------------------------------------------------------------------
  // Games are recorded against a conversation, so the panel needs a real id.
  const [game, setGame] = useState<{ resume: string | null } | null>(null);
  const [pausedGame, setPausedGame] = useState<string | null>(null);
  useEffect(() => {
    setPausedGame(conversationId ? getActiveGame(conversationId) : null);
  }, [conversationId, game]);

  // The message list remounts when a game closes: show the latest messages
  // again (not on the start screens, which open at the top).
  useLayoutEffect(() => {
    if (!game && !startScreen) scrollToBottom();
  }, [game, startScreen, scrollToBottom]);

  const closeGames = () => {
    setGame(null);
    heading.current?.focus(); // the button that had focus is gone
  };

  const openGames = async (resume: string | null = null) => {
    setNotice(null);
    if (conversationId === null) {
      try {
        await createConversation();
        setGame({ resume });
      } catch (err) {
        handleSendError(err);
      }
      return;
    }
    setGame({ resume });
  };

  const submit = async (text: string) => {
    setNotice(null);
    // Typed shortcuts from the Chainlit app (not while editing a message).
    const command = editing ? "" : normalizeCommand(text);
    if (GAME_COMMANDS.has(command)) return openGames();
    if (RESUME_COMMANDS.has(command)) {
      if (pausedGame) return openGames(pausedGame);
      setNotice("There isn’t a paused game to resume.");
      return;
    }
    // Typing instead of tapping answers the check-in card too.
    if (checkInKind) markMoodGreetingShown();

    if (editing && conversationId) {
      const target = editing;
      setEditing(null);
      send.mutate(
        { conversationId, text, tempId: tempId(), replaces: target.id },
        {
          onError: (err) => {
            if ((err as ApiError)?.code === "EDIT_NOT_LATEST") {
              // Already replaced (e.g. in another tab): keep the text as a new draft.
              writeDraft(conversationId, text);
              setComposerKey((k) => k + 1);
              setNotice("That message can no longer be edited. Your text is in the message box.");
              return;
            }
            setEditing({ ...target, content: text }); // the edited text goes back in the box
            handleSendError(err);
          },
        },
      );
      return;
    }

    let id = conversationId;
    if (id === null) {
      try {
        id = await createConversation({ fromSend: true });
      } catch (err) {
        writeDraft("new", text); // nothing is lost if creation fails
        setComposerKey((k) => k + 1);
        handleSendError(err);
        return;
      }
    }
    send.mutate({ conversationId: id, text, tempId: tempId() }, { onError: handleSendError });
  };

  const dropMessage = (m: ChatMessage) => {
    if (!conversationId) return;
    qc.setQueryData<ConversationDetail>(
      keys.detail(conversationId),
      (d) => d && { ...d, messages: d.messages.filter((x) => x.id !== m.id) },
    );
  };

  const retry = (m: ChatMessage) => {
    if (!conversationId) return;
    dropMessage(m);
    send.mutate(
      {
        conversationId,
        text: m.content,
        interaction: m.metadata?.interaction,
        checkInMood: m.metadata?.check_in_mood,
        moodSource: m.metadata?.mood_source,
        tempId: tempId(),
      },
      { onError: handleSendError },
    );
  };

  const replyWith = (interaction: ChatInteraction, label: string) => {
    if (!conversationId) return;
    setNotice(null);
    document.getElementById("composer-input")?.focus(); // the pressed button hides while the reply comes
    send.mutate(
      { conversationId, text: label, interaction, tempId: tempId() },
      { onError: handleSendError },
    );
  };

  // A mood button: sends its sentence and the chosen mood. Under the greeting
  // the conversation does not exist yet, so it is created first, as for typing.
  const replyWithMood = async (mood: CheckInMood, text: string, source: MoodSource) => {
    setNotice(null);
    let id = conversationId;
    if (id === null) {
      try {
        id = await createConversation({ fromSend: true });
      } catch (err) {
        handleSendError(err);
        return;
      }
    }
    document.getElementById("composer-input")?.focus();
    send.mutate(
      { conversationId: id, text, checkInMood: mood, moodSource: source, tempId: tempId() },
      { onError: handleSendError },
    );
  };

  const switchMode = () => {
    if (!chosenMode) return;
    const picked = privacySwitch(chosenMode).to;
    setModeOverride(picked);
    setAnnouncement(
      picked === "ephemeral"
        ? "Private session. Not added to your history, and deleted when you leave it."
        : "Saved conversation. Added to your history once you send a message.",
    );
  };

  // The composer renders once a purpose is chosen; move focus to it then
  // (and back to it after switching the mode).
  useEffect(() => {
    if (chosenMode) document.getElementById("composer-input")?.focus();
  }, [chosenMode]);

  const endSession = async () => {
    if (!conversationId) return;
    await endPrivateSession(qc, conversationId);
    setAnnouncement("Private session ended. The conversation was deleted.");
    router.push("/chat/new");
  };

  // --- render -----------------------------------------------------------------
  const notFound = (detail.error as ApiError | null)?.status === 404;
  // Not "New conversation" everywhere a conversation has not started: next to
  // the sidebar's button of that name it read as a step still to take
  // (lib/panelTitle.ts). An opened one shows "Conversation" until it loads.
  const title =
    conversationId === null
      ? unstartedTitle({ choosing: startScreen, offersContinue: resume !== undefined, sessionType, focus })
      : data
        ? displayTitle(data)
        : "Conversation";

  // A saved Journal summary used as background: chosen on Saved summaries for a
  // new conversation (and can be turned down here), or already in use.
  const journal = useQuery({
    queryKey: keys.journal,
    queryFn: api.journal,
    enabled: conversationId === null && contextEntryId !== null,
  });
  const [declinedContext, setDeclinedContext] = useState(false);
  const pickedEntry = journal.data?.entries.find((e) => e.id === contextEntryId && e.summary);
  const startFrom = conversationId === null && !declinedContext && pickedEntry ? pickedEntry : null;
  const usingEntry = conversationId === null ? startFrom : (data?.context_entry ?? null);
  const stopUsingEntry = async () => {
    if (conversationId === null) {
      setDeclinedContext(true);
      return;
    }
    try {
      const updated = await api.updateConversation(conversationId, { clear_context: true });
      qc.setQueryData<ConversationDetail>(keys.detail(conversationId), (old) => (old ? { ...old, ...updated } : old));
    } catch {
      setNotice("We could not change that. Please try again.");
    }
  };
  // Who the conversation is about (caregiver mode); null for everyone else.
  const aboutLabel = conversationAboutLabel(
    conversationId === null && chosenPurpose === null ? undefined : focus,
    caregiver ? data?.messages : undefined,
  );
  const choosing = startScreen;
  // The line under the title says what the conversation is: its type, since
  // each answers differently (Talk freely, the ordinary kind, needs no label),
  // and who it is about. It was in the privacy banner, whose job is saved or private.
  // Before the first message the title itself names the kind (lib/panelTitle.ts),
  // so the line would only repeat it.
  const typeLabel = sessionType !== "talk" ? SESSION_LABELS[sessionType] : null;
  const titleLabel =
    conversationId === null ? null : [typeLabel, aboutLabel].filter(Boolean).join(" · ") || null;
  const greetingPreview = useQuery({
    queryKey: keys.greeting(
      sessionType,
      greetingOptions.local_hour,
      greetingOptions.variant,
      focus,
      greetingOptions.ask_mood,
    ),
    queryFn: () => api.greetingPreview(sessionType, greetingOptions, focus),
    enabled: conversationId === null && !choosing,
    staleTime: Infinity,
  });
  const greetingText = conversationId === null ? greetingPreview.data?.message : undefined;
  // The greeting asks how the user is (mood buttons under it). Counted as
  // asked for today once the conversation is created (createConversation),
  // or when its "Skip today" is pressed.
  const [greetingMoodSkipped, setGreetingMoodSkipped] = useState(false);
  const greetingAsksMood = conversationId === null && Boolean(greetingPreview.data?.asks_mood);
  // Reply controls follow the latest reply, never a safety message.
  const lastMessage = data?.messages.filter((m) => m.role !== "system").at(-1);
  // The day's mood question, wherever the user writes first today
  // (lib/moodGreeting.ts): a new conversation's greeting may ask it itself;
  // otherwise it comes on a check-in card ("Welcome back" in an older
  // conversation). Gone once anything is sent or on "Skip today"; either
  // uses the day's question.
  const memorySettings = useQuery({
    queryKey: keys.memories,
    queryFn: api.memories,
    enabled: conversationId === null ? chosenMode === "saved" : data?.privacy_mode === "saved",
  });
  // Kept in the browser too, so the next new conversation's greeting knows
  // how often to ask before these settings load (lib/moodGreeting.ts).
  const checkInFrequency = memorySettings.data?.check_in_frequency;
  useEffect(() => {
    if (checkInFrequency) rememberCheckInFrequency(checkInFrequency);
  }, [checkInFrequency]);
  const [checkInSkipped, setCheckInSkipped] = useState<string | null>(null);
  const cardKey = conversationId ?? "new";
  const checkInKind =
    !sending &&
    !game &&
    checkInSkipped !== cardKey &&
    (conversationId === null ? Boolean(greetingText) : data !== undefined)
      ? checkInCard({
          privacyMode: mode,
          isNew: conversationId === null,
          greetingAsksMood,
          messages: data?.messages,
          moodTracking: memorySettings.data?.mood_tracking_enabled,
          followUpFrequency: (onboarding.data?.persona?.values as { follow_up_frequency?: unknown } | undefined)
            ?.follow_up_frequency,
          checkInFrequency,
        })
      : null;
  const checkInQuestion = checkInKind ? checkInCardQuestion(checkInKind) : null;
  const skipCheckIn = () => {
    markMoodGreetingShown();
    setCheckInSkipped(cardKey);
    document.getElementById("composer-input")?.focus(); // the pressed button is gone
  };
  const skipGreetingMood = () => {
    markMoodGreetingShown();
    setGreetingMoodSkipped(true);
    document.getElementById("composer-input")?.focus();
  };
  // Read the greeting out once it appears (after "What would you like to do?"), with
  // the check-in card's question when one sits under it.
  useEffect(() => {
    if (!greetingText) return;
    const card = conversationId === null && checkInQuestion ? ` ${assistantName} asks: ${checkInQuestion}` : "";
    setAnnouncement(`${isPrivate ? "Private session. " : ""}${assistantName} says: ${greetingText}${card}`);
  }, [greetingText, assistantName, isPrivate, conversationId, checkInQuestion]);
  // In an opened conversation it can appear after the messages (once the
  // mood setting has loaded): bring it into view unless the user has
  // scrolled up to read.
  useLayoutEffect(() => {
    if (checkInKind && conversationId !== null && nearBottom.current) scrollToBottom();
  }, [checkInKind, conversationId, scrollToBottom]);
  // Said once when it appears, after "Opened conversation".
  const announcedCheckIn = useRef<string | null>(null);
  useEffect(() => {
    if (!checkInQuestion || conversationId === null || announcedCheckIn.current === conversationId) return;
    announcedCheckIn.current = conversationId;
    setAnnouncement(`${assistantName} asks: ${checkInQuestion}`);
  }, [checkInQuestion, conversationId, assistantName]);
  const showReplyControls =
    conversationId !== null &&
    !sending &&
    !checkInKind && // the card's question comes first; "Skip today" brings them back
    lastMessage?.role === "assistant" &&
    !lastMessage.metadata?.greeting && // nothing to continue yet
    (lastMessage.metadata?.safety_level ?? "none") === "none";
  // Today's mood question, answered with one tap like the greeting's, or skipped.
  const checkInCardView = checkInKind && checkInQuestion && (
    <section className="welcome-back" aria-labelledby="check-in-card-question">
      <p id="check-in-card-question" className="welcome-back-question">
        {checkInQuestion}
      </p>
      <MoodChips
        disabled={sending}
        onChoose={(mood, text) => {
          markMoodGreetingShown();
          replyWithMood(mood, text, checkInKind);
        }}
        onSkip={skipCheckIn}
      />
    </section>
  );
  const justPaused = lastMessage?.role === "assistant" && lastMessage.metadata?.interaction === "pause";
  // The reply asked a caregiver how they are: mood chips answer it, and the
  // reply buttons shrink to "Pause here" so the row is not crowded.
  const answeringCheckIn = showReplyControls && caregiver && asksHowCaregiverIs(lastMessage);
  // The reply being shown word by word appears as far as it has got (marked
  // as still being written, so its Listen and rating buttons wait for the end).
  const visibleMessages = (data?.messages ?? []).flatMap((m) => {
    if (m.role === "system") return [];
    if (m !== revealing) return [m];
    if (!showStreaming) return m === streamingReply ? [] : [m];
    return [{ ...m, content: shownReply, metadata: { ...m.metadata, streaming: true } }];
  });
  // Each source caution in full once, then short (lib/grounding.ts).
  const notesBefore = earlierNotes(visibleMessages);
  const adviceGiven = lastMessage?.role === "assistant" && isAdviceReply(lastMessage.metadata);
  // "Save summary" and "Play a game" wait behind "More", opened afresh for each reply.
  const [moreFor, setMoreFor] = useState<string | null>(null);
  const moreOpen = lastMessage !== undefined && moreFor === lastMessage.id;
  const moreToggle = (
    // A show/hide toggle like the others: the drawn arrow turns up while open.
    <button
      type="button"
      className="btn btn-with-icon more-toggle"
      aria-expanded={moreOpen}
      aria-controls="reply-extras"
      disabled={sending}
      onClick={() => setMoreFor(moreOpen ? null : (lastMessage?.id ?? null))}
    >
      {moreOpen ? "Fewer options" : "More options"}
      <MenuIcon name="chevron" className="toggle-chevron" />
    </button>
  );
  // The options open below the button, often below the screen's edge:
  // bring them into view so the user sees that something appeared.
  useEffect(() => {
    if (moreOpen) scrollToBottom();
  }, [moreOpen, scrollToBottom]);

  return (
    <>
      <header className="panel-header">
        <BackLink />
        <div className="panel-title">
          <h2 ref={heading} tabIndex={-1}>
            {title}
          </h2>
          {titleLabel && <p className="about-label">{titleLabel}</p>}
        </div>
        {/* Games are offered where people choose what to do next: the start
            screen and the buttons under each reply, not in the page frame. */}
      </header>

      {usingEntry && !notFound && (
        <div className="notice context-entry">
          <span>
            Using your summary “{usingEntry.title || "Conversation summary"}” as background.
          </span>
          <button className="btn" onClick={stopUsingEntry}>
            {conversationId === null ? "Don’t use it" : "Stop using it"}
          </button>
        </div>
      )}

      {notice && (
        <p className="notice error" role="alert">
          {notice} <ReportProblem area="conversations" />
        </p>
      )}

      {!game && pausedGame && (
        <div className="notice game-resume">
          <span>You have a game in progress.</span>
          <button className="btn btn-primary" onClick={() => openGames(pausedGame)}>
            Resume game
          </button>
        </div>
      )}

      {game && conversationId !== null ? (
        <GamePanel conversationId={conversationId} resumeSessionId={game.resume} onClose={closeGames} />
      ) : notFound ? (
        <div className="messages">
          <div className="empty" role="alert">
            <p>This conversation is no longer available. Private sessions are deleted when they end.</p>
            <Link className="btn btn-primary" href="/chat">
              Back to conversations
            </Link>
          </div>
        </div>
      ) : detail.isError ? (
        <div className="messages">
          <div className="empty" role="alert">
            <p>We could not open this conversation. <ReportProblem area="conversations" /></p>
            <button className="btn btn-primary" onClick={() => detail.refetch()}>
              Try again
            </button>
          </div>
        </div>
      ) : (
        <div
          className="messages"
          ref={scroller}
          onScroll={onScroll}
          // The shell's scroll buttons (components/ScrollButtons.tsx) go to the latest message here.
          data-bottom-label="Go to latest message"
        >
          {conversationId !== null && detail.isPending && (
            <LoadingLine className="empty">Opening conversation…</LoadingLine>
          )}

          {choosing && <CheckInPrompt />}
          {choosing && (
            <PurposeChoice
              showCare={caregiver}
              // Only once the profile has loaded, so caregivers never see it flash.
              offerCare={profile.isSuccess && !caregiver}
              onChoose={(type, chosen) => {
                setChosenFocus(chosen);
                setChosenPurpose(type);
              }}
              // Games have their own page: no conversation is created for them.
              onPlayGame={() => router.push("/chat/games")}
              resume={resume}
            />
          )}

          {conversationId === null && !choosing && greetingText && (
            <>
              <MessageBubble
                message={{
                  id: "greeting-preview",
                  role: "assistant",
                  content: greetingText,
                  created_at: new Date().toISOString(),
                  metadata: { greeting: true },
                }}
                assistantName={assistantName}
                avatarUrl={avatarUrl}
                onRetry={() => {}}
                onRemove={() => {}}
              />
              {/* "How are you doing today?" (at most once a day): one tap answers it, for anyone. */}
              {greetingAsksMood && !greetingMoodSkipped ? (
                <MoodChips
                  disabled={sending}
                  onChoose={(mood, text) => replyWithMood(mood, text, "greeting")}
                  onSkip={skipGreetingMood}
                />
              ) : checkInCardView ? (
                checkInCardView
              ) : (
                <p className="greeting-hint">Type your message below to begin.</p>
              )}
            </>
          )}

          {/* Shown until the greeting loads, or if it cannot be loaded. */}
          {conversationId === null && !choosing && !greetingText && (
            <div className="empty">
              <p>
                Hello! I’m {assistantName}.{" "}
                {
                  {
                    talk: "What would you like to talk about today? Type your message below to begin.",
                    journal: "How was your day? Share as much or as little as you like. I’m here to listen.",
                    information: "What would you like to know?",
                    plan: "What would you like to take a small step on?",
                  }[sessionType]
                }
              </p>
            </div>
          )}

          {data?.has_older_messages && (
            <button className="btn" onClick={loadOlder} disabled={loadingOlder} style={{ alignSelf: "center" }}>
              {loadingOlder ? "Loading…" : "Load earlier messages"}
            </button>
          )}

          {visibleMessages.map((m, i) => (
            <MessageBubble
              key={m.id}
              message={m}
              notesShownBefore={notesBefore[i]}
              assistantName={assistantName}
              avatarUrl={avatarUrl}
              onRetry={retry}
              onRemove={dropMessage}
              onEdit={m.id === editableId && !game ? setEditing : undefined}
              editing={editing?.id === m.id}
              conversationId={conversationId ?? undefined}
              speech={speechFor(m)}
            />
          ))}

          {conversationId !== null && <MemoryOffers conversationId={conversationId} />}

          {/* The user's first message of the day here: today's mood question. */}
          {conversationId !== null && checkInCardView}

          {/* After a caregiver check-in question: one tap answers with a mood the user
              chose (CareMirror, Shi et al. 2026, §3.2). Typing still works as usual. */}
          {answeringCheckIn && (
            <MoodChips disabled={sending} onChoose={(mood, text) => replyWithMood(mood, text, "check_in")} />
          )}

          {showReplyControls && (
            <ReplyControls
              sessionType={sessionType}
              pausedOnly={justPaused}
              adviceGiven={adviceGiven}
              answeringCheckIn={answeringCheckIn}
              disabled={sending}
              onChoose={replyWith}
            >
              {moreToggle}
            </ReplyControls>
          )}

          {/* Second row, things to do besides answering: keep a summary, or take a break with a game.
              Its buttons show after "More" (above, or here when there are no reply buttons).
              Hidden, not removed, while a reply is coming: it belongs to the reply, like the controls above. */}
          {conversationId !== null && !game && data?.messages.some((m) => m.role === "assistant" && !m.metadata?.greeting) && (
            <div className="reply-extras" id="reply-extras" hidden={sending} data-collapsed={moreOpen ? undefined : ""}>
              {!showReplyControls && moreToggle}
              <JournalSummaryCard
                key={conversationId}
                conversationId={conversationId}
                isPrivate={isPrivate}
                reflection={sessionType === "journal"}
                canSummarize={!sending}
                afterPause={sessionType === "journal" && justPaused}
              />
              {showReplyControls && <PlayGameButton disabled={sending} onClick={() => openGames()} />}
            </div>
          )}

          {sending && !showStreaming && (
            <ThinkingBubble assistantName={assistantName} avatarUrl={avatarUrl} />
          )}
        </div>
      )}

      {/* Saved or private, just above the message box: in view before the
          first message is typed (CareMirror, Shi et al. 2026, §7.2.1), and
          switchable until it is sent. At the top, it asked about saving
          before anything had been written. */}
      {mode && !notFound && (
        <PrivacyBanner
          mode={mode}
          sessionType={sessionType}
          focus={focus}
          onEnd={isPrivate && conversationId !== null ? endSession : undefined}
          onSwitch={conversationId === null && !sending ? switchMode : undefined}
          compact={lastUserMessage !== undefined}
        />
      )}

      {!game && !choosing && !notFound && (
        <MessageComposer
          key={composerKey}
          draftKey={conversationId ?? "new"}
          disabled={sending || (conversationId !== null && !data)}
          voiceLanguage={voiceLanguage}
          onSend={submit}
          editText={editing?.content ?? null}
          onCancelEdit={() => setEditing(null)}
          // Shown once the profile has loaded, so U.S. users never see the
          // generic wording flash first.
          note={profile.isPending ? undefined : chatSafetyNote(profile.data?.values?.country)}
          shortNote={profile.isPending ? undefined : chatSafetyNoteShort(profile.data?.values?.country)}
        />
      )}

      <LiveAnnouncer message={announcement} />
    </>
  );
}
