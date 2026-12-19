"""FastAPI application entry point for onboarding, avatar selection, and chat.

This module wires together the in-memory repositories and the Gemini-backed chat
service so the frontend can drive persona customization and conversation flows.
"""

# Environment variables and operating-system access.
import asyncio
import json
import logging
import os
# Cleanup of generated response text.
import re
# FastAPI application startup and shutdown lifecycle.
from contextlib import asynccontextmanager
# Time windows for caregiver strain (gmmar/caregiving.py).
from datetime import UTC, date, datetime, timedelta
# Project paths for configuration and media assets.
from pathlib import Path
# Type annotations for request parameters.
from typing import Annotated, Any
from collections.abc import AsyncIterator, Awaitable, Callable
# UUID parsing for API path parameters.
from uuid import UUID, uuid4

# Loading configuration from the project environment file.
from dotenv import load_dotenv
# FastAPI routing, dependency injection, and request bodies.
from fastapi import (
    Depends,
    File,
    Form,
    FastAPI,
    Header,
    HTTPException,
    Body,
    Query,
    UploadFile,
)
# JSON-formatted HTTP error responses and streamed chat replies.
from fastapi.responses import JSONResponse, StreamingResponse
# SQL statement helper for the database health check.
from sqlalchemy import select, text
# Async SQLAlchemy session type used in route dependencies.
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

# Accessibility definitions, validation, persistence, and API contracts.
from .accessibility.definition import (
    get_accessibility_defaults,
    get_public_accessibility_schema,
)
from .accessibility.repository import AccessibilityRepository
from .accessibility.schemas import (
    AccessibilityResponse,
    AccessibilityUpdateRequest,
)
from .accessibility.validation import (
    current_value as current_accessibility_value,
    validate_accessibility_values,
)
# Approved activity request models and readiness response types.
from .activity.models import (
    ActivityActionRequest,
    ActivityReadiness,
)
# Deterministic activity intent and readiness rules.
from .activity.policy import (
    READINESS_QUESTIONS,
    activity_request_cancelled,
    activity_request_detected,
    parse_readiness_answer,
    requested_activity_categories,
)
# Activity catalog queries and interaction persistence.
from .activity.repository import ActivityRepository
# Constrained Gemini selection over eligible activity IDs.
from .activity.selector import ActivitySelector
# Approved activity recommendation orchestration.
from .activity.service import ActivityService
# Generic game API request and response contracts.
from .games.core.models import (
    GameActionRequest,
    GameSessionResponse,
    StartGameRequest,
)
# Game-session persistence and orchestration.
from .games.core.collection import is_southern
from .games.core.repository import GameSessionRepository
from .games.core.service import GameService
# Shared safety adapter for free-text game actions.
from .games.core.safety import GameSafetyService
# Built-in plugin registration.
from .games.bootstrap import register_games
# Database session dependency and startup schema initialization.
from .database.models import JournalEntry, Message
from .conversation.topic_title import topic_title_from_message
from .database.session import async_session_factory, get_db_session, init_db
# Persistence operations for conversations and messages.
from .conversation.repository import (
    ConversationNotFoundError,
    ConversationRepository,
)
from .community.offer import LONELY_OFFER_COOLDOWN, GroupOffer, decide_group_offer
from .community.repository import CommunityGroupRepository
from .community.local import local_groups_note, suggest_city
from .conversation.clock import current_date_note
from .mood.overview import PRIVATE_NOTE as PRIVATE_MOOD_NOTE
from .mood.overview import TRACKING_OFF_NOTE, asks_about_own_mood, chosen_moods, mood_overview_note
from .reminders.overview import PRIVATE_NOTE as PRIVATE_REMINDERS_NOTE
from .reminders.overview import asks_about_reminders, is_schedule_question, reminders_overview_note
from .reminders.repository import ReminderRepository, reminder_dict
from .weather import (
    WeatherService,
    asks_about_weather,
    greeting_line,
    lookups_enabled,
    units_for,
    weather_metadata,
    weather_note,
)
from .community.routes import groups_locale, profile_location
from .user_profile.places import US_STATE_NAMES
from .community.routes import router as community_router
from .conversation.greeting import check_in_card_question
from .conversation.mood_titles import is_mood_title, mood_title
from .conversation.routes import owned_entry, owned_photo
from .conversation.routes import router as conversation_router

# Authentication identity dependency for API routes.
from .dependencies import get_current_user_id
from .auth.routes import router as auth_router
from .auth.cleanup import run_auth_cleanup_daily
from .conversation.cleanup import run_private_session_cleanup
from .gmmar.session_modes import SessionType
# Caregiver strain, and any user's low mood, over several turns.
from .gmmar.caregiving import (
    CHECK_IN_COOLDOWN,
    CHECK_IN_WINDOW,
    check_in_cooldown,
    care_turns_in_a_row,
    NUDGE_COOLDOWN,
    STRAIN_WINDOW,
    MoodRecord,
    SupportKind,
    SupportNudge,
    decide_support_nudge,
    is_caregiver_profile,
    is_low_mood_turn,
    is_strained_care_turn,
    is_strained_check_in_mood,
    CHECK_IN_MOOD_AFFECTS,
)
# When the assistant may ask follow-up questions, and the reply controls.
from .gmmar.initiative import (
    PAUSE_REPLIES,
    Interaction,
    is_pause_phrase,
    is_pause_request,
    is_reply_button_text,
    normalize_frequency,
    offers_suggestions,
)
from .journal.routes import router as journal_router
# The user's mood history: see, correct or forget what was noted.
from .mood.routes import router as mood_router
from .mood.check_ins import router as mood_check_in_router
from .photos.routes import router as photos_router
from .photos.story import PhotoStoryWriter, router as photo_story_router
# Optional wellbeing questionnaires, kept only for the user.
from .wellbeing.routes import router as wellbeing_router
# Thumbs up/down on replies, for evaluation (backend/feedback/report.py).
from .feedback.routes import router as feedback_router
from .journal.summary import JournalSummarizer
# Reminders: the API, the dispatcher, and "Remind me ..." in chat.
from .reminders.dispatch import run_reminder_dispatch
from .reminders.push import log_push_status
from .reminders.extractor import ReminderExtractor
from .reminders.policy import (
    asks_for_reminder,
    awaiting_reminder_time,
    missing_time,
    proposal_from_extraction,
    reminder_note,
)
from .reminders.routes import router as reminders_router
from .reminders.schedule import zone as reminder_zone
# In-memory conversation-stage state management.
from .gmmar.state_repository import conversation_state_repository
# Rotates fixed replies so the same canned text is not sent twice in a row.
from .gmmar.repetition import pick_unused
# GMMAR stages for activity recommendation gating.
from .gmmar.models import GMMARStage, Subject, TurnAnalysis
from .gmmar.generator import PROMPT_VERSION
from .gmmar.analyzer import caregiver_profile_context
# The profile's country picks health sources and emergency numbers.
from .user_profile.country import knowledge_locale_for, safety_region_for
# Country and city that disagree are confirmed before saving.
from .user_profile.places import place_mismatch
# Persona defaults and public onboarding schema.
from .persona.definition import (
    get_persona_defaults,
    get_public_persona_schema,
)
# Persona persistence for the current user.
from .persona.repository import PersonaRepository
# Validation of submitted persona settings.
from .persona.validation import (
    PersonaValidationError,
    validate_persona_values,
)

# User-profile defaults and public profile schema.
from .user_profile.definition import (
    get_profile_defaults,
    get_public_profile_schema
)
# User-profile persistence.
from .user_profile.repository import UserProfileRepository
# Validation of submitted profile settings.
from .user_profile.validation import (
    UserProfileValidationError,
    validate_user_profile,
)

# Enabled avatar catalog and its public representation.
from .avatar.catalog import (
    AVATAR_CATALOG_BY_ID,
    get_public_avatar_catalog,
    get_public_avatar_pairs,
)
# Persistence for a user's selected avatar.
from .avatar.repository import AvatarRepository
# Avatar API request and response schemas.
from .avatar.schemas import (
    UserAvatarResponse,
    AvatarSelectionRequest,
)
# Resolution of avatar selections into frontend-ready data.
from .avatar.resolver import resolve_avatar

# Model-based classification of safety risk.
from .safety.classifier import SafetyClassifier
# Safety severity values used by chat routing.
from .safety.models import SafetyCategory, SafetyLevel
# Persistence of safety assessment events.
from .safety.repository import SafetyEventRepository
# Region-specific emergency and support contacts.
from .safety.resources import SAFETY_RESOURCES_BY_REGION
from .safety.responses import possible_concern_response, safety_language
# Safety assessment and escalation pipeline.
from .safety.service import SafetyService
# API request, response, and conversation schemas.
from .schemas import (
    ChatRequest,
    ChatHistoryMessage,
    ChatResponse,
    ConversationHistoryMessage,
    ConversationStartRequest,
    PersonaResponse,
    PersonaUpdateRequest,
    ProfileResponse,
    ProfileUpdateRequest,
)
# Memory API schemas and user decisions.
from .memory.models import (
    MemoryAddRequest,
    MemoryCandidate,
    MemoryCandidateResponse,
    MemoryDecision,
    MemoryDecisionRequest,
    MemoryListResponse,
    MemorySensitivity,
    MemorySettingsRequest,
    MemorySettingsResponse,
    MemorySubject,
    MemoryType,
    MemoryUpdateRequest,
    SummaryMemorySave,
    SummaryMemorySuggestion,
    SummaryMemorySuggestions,
    readable_memory_value,
)
# Rules controlling memory extraction and updates.
from .memory.policy import (
    added_memory_is_allowed,
    asks_to_remember,
    candidate_is_allowed,
    mentions_never_stored,
    memory_value_is_allowed,
    only_asks,
    user_asked_not_to_remember,
)
# Database operations for user memories.
from .memory.repository import MemoryRepository, MemoryValueNotAllowed, check_in_frequency_of
# Selection and rendering of memory prompt context.
from .memory.retrieval import (
    render_memory_context,
    select_memories_for_prompt,
)
# Approved knowledge retrieval for factual wellness answers.
from .knowledge.grounding import asks_for_information, determine_grounding
from .knowledge.policy import KnowledgeNeed, add_care_recipient_context, build_query_plan
from .knowledge.renderer import render_retrieved_context
from .knowledge.retrieval import knowledge_service
# Conversation summaries and summary persistence.
from .memory.summary import (
    ConversationSummarizer,
    ConversationSummaryRepository,
    SUMMARY_INTERVAL,
)
# Onboarding API request and response schemas.
from .onboarding.schemas import (
    OnboardingStatusResponse,
    OnboardingResultResponse,
    OnboardingSubmission,
)

# Chat orchestration and model-backed response generation.
from .services.chatbot import chatbot_service
from .timing import TurnTimings
from .llm.router import AllModelsUnavailableError
# Audio-to-text service; output is routed back through the regular chat handler.
from .speech.models import SpeechTranscript
from .speech.formats import resolve_audio_mime_type
from .speech.policy import voice_transcript_requires_confirmation
from .speech.transcription import GeminiSpeechToText
# Serving avatar and other static media files.
from fastapi.staticfiles import StaticFiles
# Log format, level and optional log file for the backend's loggers.
from .logging_setup import configure_logging


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
configure_logging()
logger = logging.getLogger(__name__)

# Keep all onboarding and session state in memory for the current server process.
persona_repository = PersonaRepository()
user_profile_repository = UserProfileRepository()
avatar_repository = AvatarRepository()


# Personas and avatars live in the database, and the repositories need a
# session (a database error is raised, not hidden). Each helper opens its own
# session so callers that manage a request transaction are unaffected.
async def _get_persona(user_id: str):
    async with async_session_factory() as session:
        return await persona_repository.get_by_user(user_id, session=session)


async def _game_user_context(user_id: str) -> dict:
    """What a game needs about the player: the assistant's speaking style, so
    a game's reactions sound like the assistant (games/core/reactions.py),
    and whether the seasons are the other way round where they live (the
    sticker albums, games/core/collection.py)."""
    persona = await _get_persona(user_id)
    values = (persona or {}).get("values") or {}
    return {"speaking_style": values.get("speaking_style"), "southern": await _lives_south(user_id)}


async def _lives_south(user_id: str) -> bool:
    profile = await user_profile_repository.get_by_user(user_id)
    return is_southern((profile or {}).get("values"))


async def _get_avatar(user_id: str):
    async with async_session_factory() as session:
        return await avatar_repository.get_by_user(user_id, session=session)


async def _greeting_context(user_id: str) -> dict:
    """Names and question setting for the opening greeting (conversation/greeting.py)."""
    persona = await _get_persona(user_id)
    persona_values = (persona or {}).get("values") or {}
    assistant_name = persona_values.get("display_name") or (
        resolve_avatar(await _get_avatar(user_id)) or {}
    ).get("display_name")
    profile = await user_profile_repository.get_by_user(user_id)
    profile_values = (profile or {}).get("values") or {}
    async with async_session_factory() as session:
        # The mood greeting is not offered while *Mood tracking* is off, nor
        # with check-ins set to "Only when I bring it up".
        mood_tracking = await memory_repository.is_mood_tracking_enabled(
            session=session, user_id=user_id
        )
        check_in_frequency = await memory_repository.get_check_in_frequency(
            session=session, user_id=user_id
        )
    return {
        "assistant_name": str(assistant_name or ""),
        "preferred_name": profile_values.get("preferred_name"),
        "weather_line": await _greeting_weather_line(profile_values),
        "follow_up_frequency": normalize_frequency(
            persona_values.get("follow_up_frequency")
        ),
        "mood_tracking": mood_tracking,
        "check_in_frequency": check_in_frequency,
        # Greets in Chinese when that is the preferred language (About you).
        "language": profile_values.get("language"),
    }


async def _weather_lookup(profile_values: dict[str, Any] | None):
    values = profile_values or {}
    location = values.get("location")
    location = location.strip() if isinstance(location, str) else ""
    if not location:
        return location, None
    lookup = await weather_service.lookup(
        location=location,
        us_state=values.get("us_state") if values.get("country") == "united_states" else None,
        country=values.get("country"),
        country_other=values.get("country_other") if values.get("country") == "other" else None,
    )
    return location, lookup


async def _greeting_weather_line(profile_values: dict[str, Any] | None) -> str | None:
    """"It may be icy today, ..." for the greeting, only on a notable day
    and only with a city in the profile. Never delays the greeting for long."""
    if not lookups_enabled():
        return None
    try:
        _location, lookup = await asyncio.wait_for(
            _weather_lookup(profile_values), timeout=GREETING_WEATHER_WAIT
        )
    except (TimeoutError, asyncio.TimeoutError):
        return None
    except Exception:
        logger.warning("Weather for the greeting failed.", exc_info=True)
        return None
    if lookup is None or lookup.report is None:
        return None
    return greeting_line(lookup.report, units_for(profile_values))


async def _save_persona(*, user_id: str, values: dict):
    async with async_session_factory() as session:
        async with session.begin():
            await conversation_repository.ensure_user(session=session, user_id=user_id)
            return await persona_repository.save_for_user(
                user_id=user_id, values=values, session=session
            )


async def _save_avatar(*, user_id: str, **avatar):
    async with async_session_factory() as session:
        async with session.begin():
            await conversation_repository.ensure_user(session=session, user_id=user_id)
            return await avatar_repository.save(user_id=user_id, session=session, **avatar)
gmmar_state_repository = conversation_state_repository
conversation_repository = ConversationRepository()
community_group_repository = CommunityGroupRepository()
memory_repository = MemoryRepository()
conversation_summary_repository = ConversationSummaryRepository()
memory_extractor = chatbot_service.memory_extractor
reminder_extractor = ReminderExtractor(router=chatbot_service.router)
conversation_summarizer = ConversationSummarizer(
    router=chatbot_service.router,
)

safety_service = SafetyService(
    classifier=SafetyClassifier(router=chatbot_service.router),
    classifier_timeout_seconds=18.0,
    # Both attempts together: the reply cannot start before the safety
    # check, and two full attempts could hold it for 36 seconds. 12 seconds
    # still lets one attempt move past a stalled model (6 seconds each, see
    # llm/config.py) to the next.
    classifier_budget_seconds=12.0,
    resources=SAFETY_RESOURCES_BY_REGION.get(
        os.getenv("DEPLOYMENT_REGION", "default"),
        SAFETY_RESOURCES_BY_REGION["default"],
    ),
)

safety_event_repository = SafetyEventRepository()
activity_repository = ActivityRepository()
activity_service = ActivityService(
    repository=activity_repository,
    selector=ActivitySelector(
        router=chatbot_service.router,
    ),
)
game_service = GameService(repository=GameSessionRepository())
game_safety_service = GameSafetyService(safety_service)
# The user's own reminders, for "What do I have today?" (reminders/overview.py).
reminder_repository = ReminderRepository()
# Weather for the city in the profile (backend/weather): replies about the
# weather and the greeting on a notable day.
weather_service = WeatherService()
# A greeting never waits longer than this for the weather; it is sent
# without it instead.
GREETING_WEATHER_WAIT = 2.5
accessibility_repository = AccessibilityRepository()
speech_to_text_provider = GeminiSpeechToText(
    router=chatbot_service.router,
)

# Work that runs after a chat reply has been sent: memory extraction and
# the conversation summary. Neither changes the reply, so the user should
# not wait for them. Tasks are kept here so they are not garbage-collected
# and can be awaited at shutdown and in tests.
_background_tasks: set[asyncio.Task] = set()
_summaries_in_progress: set[str] = set()


async def _run_after_reply(coroutine) -> None:
    """Start work that must not delay the reply (tests run it inline)."""
    task = asyncio.create_task(coroutine)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


def states_information(result) -> bool:
    """Whether a reply gave information or suggestions that sources could back.

    Ask, Greeting and Mirror replies state no health facts. Neither does a
    reply of any stage that only offers ideas: "I'd like to learn cooking" got
    "Learning to cook is a wonderful step... Would you like some simple recipe
    ideas?" (a Match reply) under "I couldn't find this in my approved health
    sources", which warned about nothing. The ideas come next turn, and get
    their own source check.
    """
    if result.gmmar_stage not in (None, GMMARStage.MATCH, GMMARStage.RECOMMEND):
        return False
    return bool(result.suggestions) or not offers_suggestions(result.message)


def _discard_task(task: asyncio.Task | None) -> None:
    """Cancel a task whose result is no longer needed, without warnings."""
    if task is None:
        return
    if not task.done():
        task.cancel()
    # Mark any exception as retrieved ("Task exception was never retrieved").
    task.add_done_callback(lambda t: t.cancelled() or t.exception())


async def _group_offer_for(
    *,
    session: AsyncSession,
    user_id: str,
    analysis: TurnAnalysis | None,
    safety_level: SafetyLevel | None,
    session_type: SessionType,
    mood_tracking: bool,
    profile_values: dict[str, Any] | None,
) -> GroupOffer | None:
    """Whether this reply offers "Find a group" (backend/community/offer.py)."""
    if analysis is None or not (analysis.asks_about_groups or analysis.feels_lonely):
        return None
    now = datetime.now(UTC)
    async with session.begin():
        has_groups = await community_group_repository.any_shown(
            session=session,
            locale=groups_locale(profile_values),
            now=now,
            location=profile_location(profile_values),
        )
        last_lonely_offer_at = await conversation_repository.last_group_offer_at(
            session=session, user_id=user_id, since=now - LONELY_OFFER_COOLDOWN
        )
    if last_lonely_offer_at is not None and last_lonely_offer_at.tzinfo is None:
        last_lonely_offer_at = last_lonely_offer_at.replace(tzinfo=UTC)  # SQLite: naive UTC
    return decide_group_offer(
        analysis=analysis,
        safety_level=safety_level,
        session_type=session_type,
        mood_tracking=mood_tracking,
        has_groups=has_groups,
        last_lonely_offer_at=last_lonely_offer_at,
        now=now,
    )


async def _local_groups_context(
    *,
    session: AsyncSession,
    analysis: TurnAnalysis | None,
    profile_values: dict[str, Any] | None,
) -> dict[str, str] | None:
    """When the user asks about groups, the checked local groups for the
    city or region in their profile, or a note that there are none, so the
    reply names real local groups or says plainly it has none
    (backend/community/local.py)."""
    if analysis is None or not analysis.asks_about_groups:
        return None
    location = profile_location(profile_values)
    async with session.begin():
        shown = await community_group_repository.list_shown(
            session=session,
            locale=groups_locale(profile_values),
            location=location,
        )
    return local_groups_note(
        [group for group in shown if group.local], has_location=bool(location)
    )


async def _support_nudge_for(
    *,
    session: AsyncSession,
    user_id: str,
    user_message: str,
    session_type: SessionType,
    kind: SupportKind = SupportKind.CAREGIVER,
) -> SupportNudge | None:
    """Whether a strained caregiver's reply should suggest support or a break,
    or (``SupportKind.WELLBEING``) whether any user who has sounded low for
    a while should be asked what might help.

    Looks at the moods recorded on the user's recent replies across saved
    conversations (see gmmar/caregiving.py). Both kinds share the cooldown.
    """
    now = datetime.now(UTC)
    async with session.begin():
        rows = await conversation_repository.recent_assistant_metadata(
            session=session,
            user_id=user_id,
            since=now - STRAIN_WINDOW,
        )
        last_nudge_at = await conversation_repository.last_support_nudge_at(
            session=session,
            user_id=user_id,
            since=now - NUDGE_COOLDOWN,
        )
    if last_nudge_at is not None and last_nudge_at.tzinfo is None:
        last_nudge_at = last_nudge_at.replace(tzinfo=UTC)  # SQLite: naive UTC
    recent = [
        MoodRecord(
            strained=(
                bool(metadata.get("caregiver_strain"))
                if kind == SupportKind.CAREGIVER
                # A caregiver's strained turn was a low turn too.
                else bool(metadata.get("low_mood") or metadata.get("caregiver_strain"))
            ),
            nudged=bool(metadata.get("support_nudge")),
            # SQLite returns naive UTC datetimes.
            created_at=(
                created_at
                if created_at.tzinfo is not None
                else created_at.replace(tzinfo=UTC)
            ),
        )
        for metadata, created_at in rows
    ]
    return decide_support_nudge(
        strained_now=True,
        recent=recent,
        now=now,
        user_message=user_message,
        session_type=session_type,
        last_nudge_at=last_nudge_at,
    )


async def _finished_analysis(task: asyncio.Task | None) -> TurnAnalysis | None:
    """Wait for an early turn analysis; None if there is none or it failed.

    A failure is left on the task, so ``respond`` still sees and handles it.
    """
    if task is None:
        return None
    await asyncio.wait({task})
    if task.cancelled() or task.exception() is not None:
        logger.warning(
            "Turn analysis unavailable for knowledge topics; using keywords."
        )
        return None
    return task.result()


async def wait_for_background_work() -> None:
    """Wait until every after-reply task has finished."""
    while _background_tasks:
        await asyncio.gather(*list(_background_tasks), return_exceptions=True)


# A memory the user asked for ("Can you remember that I prefer short
# answers?") is saved before the reply, so the reply can say truthfully
# whether it was kept. Extraction starts with the turn analysis and is
# usually done by then; the reply waits at most this long for it.
REMEMBER_WAIT_SECONDS = 8.0
# The same for "Remind me to ...": the reply says a reminder is waiting to be
# confirmed only if one could be read from the message.
# Room for a first model that fails (5 s each, llm/config.py) and a backup.
REMINDER_WAIT_SECONDS = 12.0


def _reminder_timezone(name: str | None) -> str:
    """The browser's time zone; UTC when it is missing or not a real zone."""
    if name:
        try:
            reminder_zone(name)
            return name
        except ValueError:
            pass
    return "UTC"


async def _propose_reminder(
    *,
    message: str,
    extraction: asyncio.Task | None,
    timezone: str,
) -> tuple[str, dict | None]:
    """The reminder to offer for confirmation. Returns the outcome (a
    REMINDER_NOTES key) and the proposal. Nothing is saved here."""
    if extraction is None:
        return "unavailable", None
    done, _ = await asyncio.wait({extraction}, timeout=REMINDER_WAIT_SECONDS)
    if not done:
        _discard_task(extraction)
        logger.warning("Requested reminder took too long to extract.")
        return "unavailable", None
    if extraction.cancelled() or extraction.exception() is not None:
        logger.warning("Requested reminder could not be extracted.")
        return "unavailable", None
    now = datetime.now(UTC)
    proposal = proposal_from_extraction(
        extraction.result(),
        user_message=message,
        timezone=timezone,
        now=now,
    )
    if proposal is not None:
        return "proposed", proposal
    # Only the time is missing: ask for just that. The "missing_time" note
    # gets what it is about, not a card (nothing is offered yet).
    about = missing_time(extraction.result(), user_message=message, timezone=timezone, now=now)
    return ("missing_time", about) if about is not None else ("unclear", None)

# What the reply is told about the request. Values are quoted as data.
_NOT_KEPT = "Do not say you noted, saved or will remember it"
REMEMBER_NOTES = {
    "saved": (
        "The user asked you to remember something, and the app saved it to "
        "their memories: {values}. Confirm briefly, in your own words, that "
        "you will remember it. They can change or remove it in Memories."
    ),
    "saved_some": (
        "The user asked you to remember several things. The app saved {values}, "
        "but something else they asked for cannot be kept as a memory (for "
        "example health details, medicines, other people's private details or "
        "ID numbers). Confirm what was saved and say kindly that the rest "
        "could not be kept."
    ),
    "already_saved": (
        "The user asked you to remember something you already remember: "
        "{values}. Say briefly that you already have that."
    ),
    "not_allowed": (
        "The user asked you to remember something that cannot be kept as a "
        "memory (for example health details, medicines, other people's private "
        f"details, or ID numbers). Nothing was saved. {_NOT_KEPT}; say "
        "kindly that you can't keep that as a memory. If it "
        "helps, they can save a summary of this conversation to their Journal."
    ),
    "not_found": (
        "The user asked you to remember something, but it was not clear what "
        f"to keep, so nothing was saved. {_NOT_KEPT}; ask "
        "briefly what they would like you to remember."
    ),
    "unavailable": (
        "The user asked you to remember something, but it could not be saved "
        f"just now. {_NOT_KEPT}; say it could not be saved "
        "right now and that they can try again or add it on the Memories page."
    ),
    "memory_off": (
        "The user asked you to remember something, but memory is turned off "
        f"in their settings, so nothing was saved. {_NOT_KEPT}; "
        "mention they can turn memory on in Memories if they would like."
    ),
    "journal": (
        "The user asked you to remember something. Memories are not saved "
        f"during a reflection, so nothing was saved. {_NOT_KEPT}; "
        "mention they can add it on the Memories page or save a "
        "summary of this reflection to their Journal."
    ),
}


async def _save_requested_memories(
    *,
    session: AsyncSession,
    user_id: str,
    conversation_id: str,
    source_message_id: str,
    message: str,
    extraction: asyncio.Task | None,
    caregiver: bool,
) -> tuple[str, list[dict]]:
    """Save what the user asked to be remembered. Returns the outcome (a
    REMEMBER_NOTES key) and the memories it names: saved now, or, for
    "already_saved", the ones already kept."""
    # Without an extraction, a message that names something never stored
    # (a medicine, an ID number...) is still refused rather than "try again".
    unavailable = "not_allowed" if mentions_never_stored(message) else "unavailable"
    if extraction is None:
        return unavailable, []
    done, _ = await asyncio.wait({extraction}, timeout=REMEMBER_WAIT_SECONDS)
    if not done:
        _discard_task(extraction)
        logger.warning("Requested memory took too long to extract.")
        return unavailable, []
    if extraction.cancelled() or extraction.exception() is not None:
        logger.warning("Requested memory could not be extracted.")
        return unavailable, []
    candidates = extraction.result().candidates[:3]
    if not candidates:
        return "not_found", []
    allowed = [
        candidate
        for candidate in candidates
        if candidate_is_allowed(candidate, caregiver=caregiver, requested=True)
    ]
    if not allowed:
        return "not_allowed", []
    saved: list[dict] = []
    already: list[dict] = []
    async with session.begin():
        for candidate in allowed:
            current = await memory_repository.find_current_by_key(
                session=session,
                user_id=user_id,
                key=candidate.key,
                subject=candidate.subject,
            )
            same_value = current is not None and (
                current["value"].strip().casefold()
                == candidate.value.strip().casefold()
            )
            if same_value or await memory_repository.has_value(
                session=session,
                user_id=user_id,
                value=candidate.value,
                subject=candidate.subject,
                include_pending=False,
            ):
                already.append({"value": candidate.value})
                continue
            saved.append(
                await memory_repository.save_confirmed(
                    session=session,
                    user_id=user_id,
                    candidate=candidate,
                    source_type="user_requested",
                    conversation_id=conversation_id,
                    source_message_id=source_message_id,
                )
            )
    if saved:
        return ("saved" if len(allowed) == len(candidates) else "saved_some"), saved
    return "already_saved", already


def _remember_note(outcome: str, memories: list[dict]) -> dict:
    values = ", ".join(json.dumps(memory["value"], ensure_ascii=False) for memory in memories)
    return {
        "type": "memory_request",
        "content": REMEMBER_NOTES[outcome].format(values=values),
    }


async def _offer_memory_after_reply(
    *,
    sessions: async_sessionmaker,
    user_id: str,
    conversation_id: str,
    source_message_id: str,
    user_message: str,
    recent_history: list[dict],
    existing_memories: list[dict],
    caregiver_context: str | None = None,
) -> None:
    """Extract at most one memory offer; it is shown with the next reply.

    ``caregiver_context`` (caregivers only) also allows a memory about the
    person they care for, under the stricter rules in memory/policy.py.
    """
    if only_asks(user_message):
        return  # Questions and requests state nothing to remember.
    try:
        extraction = await memory_extractor.extract(
            user_message=user_message,
            recent_history=recent_history,
            existing_memories=existing_memories,
            caregiver_context=caregiver_context,
        )
    except AllModelsUnavailableError as exc:
        logger.warning(
            "Memory extraction unavailable; attempts=%d",
            len(exc.attempts),
        )
        return
    except Exception:
        logger.exception("Memory extraction failed.")
        return
    try:
        for candidate in extraction.candidates:
            if not candidate_is_allowed(
                candidate,
                caregiver=caregiver_context is not None,
            ):
                continue
            async with sessions() as session, session.begin():
                if not await conversation_repository.message_exists(
                    session=session,
                    user_id=user_id,
                    message_id=source_message_id,
                ):
                    return  # The user edited this message away meanwhile.
                current = await memory_repository.find_current_by_key(
                    session=session,
                    user_id=user_id,
                    key=candidate.key,
                    subject=candidate.subject,
                )
                if (
                    current is not None
                    and current["value"].strip().casefold()
                    == candidate.value.strip().casefold()
                ):
                    continue
                if await memory_repository.has_value(
                    session=session,
                    user_id=user_id,
                    value=candidate.value,
                    subject=candidate.subject,
                ):
                    continue  # Already kept or offered under another key.
                await memory_repository.create_candidate(
                    session=session,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    source_message_id=source_message_id,
                    candidate=candidate,
                )
            break
    except Exception:
        # E.g. the conversation was deleted before extraction finished.
        logger.exception("Saving a memory offer failed.")


async def _update_summary_after_reply(
    *,
    sessions: async_sessionmaker,
    user_id: str,
    conversation_id: str,
    previous_summary: str | None,
    covered_count: int,
    messages: list[dict],
) -> None:
    if conversation_id in _summaries_in_progress:
        return  # A summary started by an earlier reply covers these messages.
    _summaries_in_progress.add(conversation_id)
    try:
        try:
            summary_result = await conversation_summarizer.summarize(
                previous_summary=previous_summary,
                messages=messages,
            )
        except AllModelsUnavailableError as exc:
            logger.warning(
                "Conversation summary unavailable; attempts=%d",
                len(exc.attempts),
            )
            return
        async with sessions() as session, session.begin():
            await conversation_summary_repository.save(
                session=session,
                user_id=user_id,
                conversation_id=conversation_id,
                summary=summary_result.summary,
                covered_message_count=covered_count + len(messages),
                last_message_id=messages[-1]["id"],
            )
    except Exception:
        logger.exception("Updating the conversation summary failed.")
    finally:
        _summaries_in_progress.discard(conversation_id)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize application-wide resources when the FastAPI app starts."""
    register_games()
    await init_db()
    # Says whether reminders are pushed; a VAPID_SUBJECT the push library
    # would refuse is reported here instead of failing at the first push.
    log_push_status()
    cleanup_tasks = [
        asyncio.create_task(run_auth_cleanup_daily()),
        asyncio.create_task(run_private_session_cleanup()),
        asyncio.create_task(run_reminder_dispatch()),
    ]
    try:
        yield
    finally:
        for task in cleanup_tasks:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        # Let memory extraction / summaries from the last replies finish.
        try:
            await asyncio.wait_for(wait_for_background_work(), timeout=15)
        except TimeoutError:
            logger.warning("Background work still running at shutdown; dropped.")


app = FastAPI(
    title="PersonaBot API",
    lifespan=lifespan,
)
app.state.user_profile_repository = user_profile_repository
# Used by POST /conversations and GET /conversations/greeting.
app.state.greeting_context = _greeting_context
app.include_router(auth_router)
app.include_router(conversation_router)
app.include_router(journal_router)
app.include_router(mood_router)
app.include_router(mood_check_in_router)
app.include_router(photos_router)
app.include_router(photo_story_router)
app.include_router(wellbeing_router)
app.include_router(community_router)
app.include_router(feedback_router)
app.include_router(reminders_router)
app.state.journal_summarizer = JournalSummarizer(router=chatbot_service.router)
app.state.photo_story_writer = PhotoStoryWriter(router=chatbot_service.router)


@app.get("/accessibility/schema")
async def get_accessibility_schema():
    return {
        "title": "Accessibility preferences",
        "introduction": (
            "Choose what is comfortable. These settings are separate "
            "from your assistant’s personality."
        ),
        "fields": get_public_accessibility_schema(),
        "defaults": get_accessibility_defaults(),
    }


@app.get(
    "/users/me/accessibility",
    response_model=AccessibilityResponse,
)
async def get_my_accessibility_preferences(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    async with session.begin():
        saved = await accessibility_repository.get_by_user(
            session=session,
            user_id=user_id,
        )
    if saved is None:
        return AccessibilityResponse(values=get_accessibility_defaults())
    return AccessibilityResponse(
        id=saved["id"],
        version=saved["version"],
        values=validate_accessibility_values(
            saved["values"],
            reject_unknown_fields=False,
            invalid_as_default=True,
        ),
    )


@app.put(
    "/users/me/accessibility",
    response_model=AccessibilityResponse,
)
async def update_my_accessibility_preferences(
    request: AccessibilityUpdateRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    try:
        values = validate_accessibility_values(request.values)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=getattr(exc, "errors", {"values": str(exc)}),
        ) from exc

    async with session.begin():
        await conversation_repository.ensure_user(
            session=session,
            user_id=user_id,
        )
        saved = await accessibility_repository.save_for_user(
            session=session,
            user_id=user_id,
            values=values,
        )
    return AccessibilityResponse(
        id=saved["id"],
        version=saved["version"],
        values=saved["values"],
    )


MAX_AUDIO_BYTES = 10 * 1024 * 1024
@app.post("/speech/transcribe", response_model=SpeechTranscript)
async def transcribe_speech(
    audio: UploadFile = File(...),
    language: str = Form(default="en-US"),
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    # The user's usual language (About you), only a hint: the words are
    # written in the language spoken (speech/transcription.py). An open page
    # from before may still send en-SG or zh-SG.
    language = current_accessibility_value("language", language)
    if language not in {"en-US", "zh-CN"}:
        raise HTTPException(status_code=422, detail="Unsupported language.")

    async with session.begin():
        saved = await accessibility_repository.get_by_user(
            session=session,
            user_id=user_id,
        )
    preferences = (
        validate_accessibility_values(
            saved["values"],
            reject_unknown_fields=False,
            invalid_as_default=True,
        )
        if saved is not None
        else get_accessibility_defaults()
    )
    if not preferences["voice_input_enabled"]:
        raise HTTPException(
            status_code=403,
            detail="Voice input is turned off in accessibility preferences.",
        )

    content = await audio.read(MAX_AUDIO_BYTES + 1)
    await audio.close()
    if len(content) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail="That recording is too large. Please record a shorter message.",
        )
    if not content:
        raise HTTPException(
            status_code=422,
            detail="No audio was received. Please record again or type instead.",
        )

    declared_mime_type = audio.content_type
    mime_type = resolve_audio_mime_type(declared_mime_type, content)
    if mime_type is None:
        header_signature = content[:8].hex()
        logger.warning(
            "Unsupported speech upload: content_type=%r bytes=%d header=%s",
            declared_mime_type,
            len(content),
            header_signature,
        )
        raise HTTPException(
            status_code=415,
            detail=(
                "Unsupported audio upload. "
                f"Received Content-Type: {declared_mime_type or 'missing'}, "
                f"size: {len(content)} bytes. You can type instead."
            ),
        )

    try:
        transcript = await speech_to_text_provider.transcribe(
            audio=content,
            mime_type=mime_type,
            language=language,
        )
        transcript.requires_confirmation = voice_transcript_requires_confirmation(
            text=transcript.text,
            preferences=preferences,
        )
        return transcript
    except AllModelsUnavailableError as exc:
        logger.warning(
            "Speech transcription unavailable; attempts=%d",
            len(exc.attempts),
        )
        raise HTTPException(
            status_code=503,
            detail=(
                "Speech transcription is temporarily unavailable. "
                "Please try again or type instead."
            ),
        ) from exc
    except Exception as exc:
        error_detail = " ".join(str(exc).split())[:500]
        logger.error(
            "Speech transcription failed: %s %s",
            type(exc).__name__,
            error_detail,
        )
        raise HTTPException(
            status_code=502,
            detail="I couldn’t understand that recording. Please try again or type instead.",
        ) from exc


@app.get("/games")
async def list_games():
    return {
        "games": [
            definition.model_dump(mode="json")
            for definition in game_service.list_games()
        ]
    }


@app.get("/games/bests")
async def get_game_bests(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    """The player's best score in each game, at each level or topic: shown
    on a game's page as something to beat, never as a streak to keep."""
    return {"bests": await game_service.bests(session=session, user_id=user_id)}


@app.get("/games/collection")
async def get_game_collection(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
    x_time_zone: str | None = Header(default=None),
):
    """The stickers earned by finishing games (games/core/collection.py),
    a day being the player's own (X-Time-Zone, the browser's time zone)."""
    return await game_service.collection(
        session=session, user_id=user_id, southern=await _lives_south(user_id), time_zone=x_time_zone
    )


@app.post(
    "/games/{game_id}/sessions",
    response_model=GameSessionResponse,
)
async def start_game(
    game_id: str,
    request: StartGameRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
    # The browser's time zone: an ongoing game (My Garden) counts days in it.
    x_time_zone: str | None = Header(default=None),
):
    async with session.begin():
        await conversation_repository.ensure_user(
            session=session,
            user_id=user_id,
        )
        # No conversation_id: a game from the Games page, outside any chat.
        if request.conversation_id is not None:
            conversation = await conversation_repository.get_owned(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
            )
            if conversation is None:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "code": "CONVERSATION_NOT_FOUND",
                        "message": "Conversation was not found.",
                    },
                )

    record, view = await game_service.start_game(
        session=session,
        game_id=game_id,
        user_id=user_id,
        conversation_id=request.conversation_id,
        preferences=request.preferences,
        user_context={"time_zone": x_time_zone},
    )
    return GameSessionResponse(
        session_id=record["id"],
        game_id=record["game_id"],
        status=record["status"],
        view=view,
    )


@app.get(
    "/game-sessions/{session_id}",
    response_model=GameSessionResponse,
)
async def get_game_session(
    session_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
    x_time_zone: str | None = Header(default=None),
):
    record, view = await game_service.get_session(
        session=session,
        session_id=session_id,
        user_id=user_id,
        user_context={"time_zone": x_time_zone},
    )
    return GameSessionResponse(
        session_id=record["id"],
        game_id=record["game_id"],
        status=record["status"],
        view=view,
    )


@app.post(
    "/game-sessions/{session_id}/actions",
    response_model=GameSessionResponse,
)
async def perform_game_action(
    session_id: str,
    request: GameActionRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
    # The browser's time zone: which day a finished game's sticker belongs to.
    x_time_zone: str | None = Header(default=None),
):
    action = request.action
    # CAUTION does not stop the game: the answer goes through and the safety
    # message comes back as a gentle note (e.g. a sad memory in Memory Lane).
    caution = None
    if action.type == "submit_text":
        # The model classifier takes seconds; the game may vouch that this
        # text is only an attempt at its answer, which needs just the rules.
        low_risk = await game_service.is_low_risk_text(
            session=session,
            session_id=session_id,
            user_id=user_id,
            text=action.text or "",
        )
        safety = await game_safety_service.check_user_input(
            text=action.text or "",
            use_classifier=not low_risk,
        )
        if safety is None:
            raise HTTPException(
                status_code=503,
                detail="Safety checking is unavailable for text game actions.",
            )
        if safety.level == SafetyLevel.CAUTION:
            caution = safety
        elif safety.level != SafetyLevel.NONE:
            # URGENT, EMERGENCY (and anything newer) pause the game.
            record, view = await game_service.perform_action(
                session=session,
                session_id=session_id,
                user_id=user_id,
                action=type(action)(type="pause"),
                user_context={},
            )
            async with session.begin():
                await safety_event_repository.record(
                    user_id=user_id,
                    conversation_id=record["conversation_id"],
                    game_session_id=record["id"],
                    assessment=safety,
                    session=session,
                )
            return GameSessionResponse(
                session_id=record["id"],
                game_id=record["game_id"],
                status=record["status"],
                view=view,
                safety_message=(
                    safety.response_message
                    or "Let’s pause the game and focus on your safety."
                ),
            )

    record, view = await game_service.perform_action(
        session=session,
        session_id=session_id,
        user_id=user_id,
        action=action,
        user_context={**await _game_user_context(user_id), "time_zone": x_time_zone},
    )
    if caution is not None:
        async with session.begin():
            await safety_event_repository.record(
                user_id=user_id,
                conversation_id=record["conversation_id"],
                game_session_id=record["id"],
                assessment=caution,
                session=session,
            )
    return GameSessionResponse(
        session_id=record["id"],
        game_id=record["game_id"],
        status=record["status"],
        view=view,
        # With status still "active" this is a note, not a pause.
        safety_message=caution.response_message if caution is not None else None,
    )


MEDIA_DIR = BASE_DIR / "media"

MEDIA_DIR.mkdir(parents=True, exist_ok=True)

app.mount(
    "/media",
    StaticFiles(directory=MEDIA_DIR),
    name="media",
)


@app.exception_handler(PersonaValidationError)
async def persona_validation_error_handler(
    request,
    exc: PersonaValidationError,
):
    """Convert persona validation errors into a 422 JSON response."""
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Invalid persona configuration.",
            "errors": exc.errors,
        },
    )


@app.get("/health/database")
async def database_health(
    session: AsyncSession = Depends(get_db_session),
):
    """Confirm the configured database is reachable."""
    await session.execute(text("SELECT 1"))
    driver = str(session.bind.url).lower()
    database_name = "postgresql" if "postgres" in driver else "sqlite"
    return {"status": "ok", "database": database_name}


@app.get("/persona/schema")
async def get_persona_schema():
    """Return the editable persona onboarding schema and default values."""
    return {
        "title": "Set up your assistant",
        "introduction": (
            "Choose how your assistant talks with you, and a picture. "
            "You can change this any time in Settings, under Your assistant."
        ),
        "fields": get_public_persona_schema(),
        "defaults": get_persona_defaults(),
    }


@app.get(
    "/users/me/persona",
    response_model=PersonaResponse | None,
)
async def get_my_persona(
    user_id: str = Depends(get_current_user_id),
):
    """Fetch the current persona configuration for the authenticated user."""
    persona = await _get_persona(user_id)

    if persona is None:
        return None

    return PersonaResponse(
        id=persona["id"],
        version=persona["version"],
        values=persona["values"],
        onboarding_completed=persona[
            "onboarding_completed"
        ],
    )


@app.put(
    "/users/me/persona",
    response_model=PersonaResponse,
)
async def save_my_persona(
    request: PersonaUpdateRequest,
    user_id: str = Depends(get_current_user_id),
):
    """Validate and persist updated persona values for the authenticated user."""
    validated_values = validate_persona_values(
        request.values
    )

    saved = await _save_persona(
        user_id=user_id,
        values=validated_values,
    )

    return PersonaResponse(
        id=saved["id"],
        version=saved["version"],
        values=saved["values"],
        onboarding_completed=saved[
            "onboarding_completed"
        ],
    )


@app.get("/user-profile/schema")
async def get_user_profile_schema():
    """Return the public user profile schema and default values for onboarding."""
    return {
        "title": "A little about you",
        "introduction": (
            # Shown on About you itself, so not "change them in Settings,
            # under About you": the first-time setup adds that line
            # (app/setup/page.tsx), where it is news.
            "These short questions help your assistant "
            "give more useful replies. "
            "You can skip any question marked optional."
        ),
        "fields": get_public_profile_schema(),
        "defaults": get_profile_defaults(),
    }


@app.get("/users/me/profile")
async def get_my_profile(
    user_id: str = Depends(get_current_user_id),
):
    """Fetch the current user profile for the authenticated user."""
    return await user_profile_repository.get_by_user(
        user_id
    )


@app.put("/users/me/profile")
async def save_my_profile(
    request: ProfileUpdateRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    """Validate and persist updated profile values for the authenticated user."""
    try:
        validated = validate_user_profile(
            request.values
        )
    except UserProfileValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_PROFILE",
                "errors": exc.errors,
            },
        ) from exc

    # The country decides the emergency numbers safety replies give, so a
    # city that names another country is confirmed before saving.
    mismatch = place_mismatch(validated)
    if mismatch is not None and not request.confirm_place:
        chosen, typed, named = mismatch
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PLACE_MISMATCH",
                "message": (
                    f"You chose {chosen}, but “{typed}” sounds like it is in "
                    f"{named}. Your country decides which emergency numbers "
                    "and health information you are given."
                ),
                "field": "location",
            },
        )

    saved = await user_profile_repository.save_for_user(
        user_id=user_id,
        values=validated,
    )

    # A near-miss city name ("Bethlehm") would quietly find no local groups:
    # suggest the place a group serves, for the user to accept or not.
    city_suggestion = None
    location = validated.get("location")
    if isinstance(location, str) and location.strip():
        state = (
            dict(US_STATE_NAMES).get(validated.get("us_state"))
            if validated.get("country") == "united_states"
            else None
        )
        async with session.begin():
            metadatas = await community_group_repository.local_metadata(
                session=session, locale=groups_locale(validated)
            )
        city_suggestion = suggest_city(location, metadatas, state=state)

    return ProfileResponse(
        id=saved["id"],
        version=saved["version"],
        values=saved["values"],
        onboarding_completed=saved[
            "onboarding_completed"
        ],
        city_suggestion=city_suggestion,
    )


@app.get("/avatars/catalog")
async def get_avatar_catalog():
    """Return the public avatar catalog for frontend selection."""
    return {
        "title": "Choose your assistant’s picture",
        "instruction": (
            "Choose the picture you feel most comfortable with. "
            "You can change it later."
        ),
        "avatars": get_public_avatar_catalog(),
        "pairs": get_public_avatar_pairs(),
        "allow_no_avatar": True,
    }


@app.put(
    "/users/me/avatar/selection",
    response_model=UserAvatarResponse,
)
async def select_my_avatar(
    payload: Annotated[
        AvatarSelectionRequest,
        Body(),
    ],
    user_id: str = Depends(get_current_user_id),
):
    """Persist the user's avatar selection and return the saved response."""
    catalog_avatar_id = payload.catalog_avatar_id

    if catalog_avatar_id is None:
        saved = await _save_avatar(
            user_id=user_id,
            source="none",
            portrait_asset_id=None,
            configuration={},
        )

        return UserAvatarResponse(
            id=saved["id"],
            source="none",
            version=saved["version"],
            portrait_url=None,
            thumbnail_url=None,
            alt_text=None,
            configuration={},
        )

    catalog_avatar = AVATAR_CATALOG_BY_ID.get(
        catalog_avatar_id
    )

    if catalog_avatar is None or not catalog_avatar.enabled:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_AVATAR",
                "message": "Please choose an available avatar.",
            },
        )

    saved = await _save_avatar(
            user_id=user_id,
        source="catalog",
        portrait_asset_id=catalog_avatar.id,
        configuration={
            "catalog_avatar_id": catalog_avatar.id,
        },
    )

    return UserAvatarResponse(**resolve_avatar(saved))


@app.get(
    "/users/me/avatar",
    response_model=UserAvatarResponse | None,
)
async def get_my_avatar(
    user_id: str = Depends(get_current_user_id),
):
    """Return the current avatar selection for the authenticated user."""
    saved = await _get_avatar(user_id)

    if saved is None:
        return None

    return UserAvatarResponse(**resolve_avatar(saved))


@app.get(
    "/users/me/onboarding",
    response_model=OnboardingStatusResponse,
)
async def get_my_onboarding_status(
    user_id: str = Depends(get_current_user_id),
):
    """Return the onboarding completion state and any saved persona/avatar data."""
    persona = await _get_persona(user_id)

    saved_avatar = await _get_avatar(user_id)

    avatar = resolve_avatar(saved_avatar)

    completed = (
        persona is not None
        and avatar is not None
    )

    return OnboardingStatusResponse(
        completed=completed,
        persona=persona,
        avatar=avatar,
    )


@app.put(
    "/users/me/onboarding",
    response_model=OnboardingResultResponse,
)
async def complete_my_onboarding(
    payload: Annotated[
        OnboardingSubmission,
        Body(),
    ],
    user_id: str = Depends(get_current_user_id),
):
    # 1. Validate everything before saving anything.
    """Validate onboarding data, save the persona and avatar, and mark onboarding complete."""
    try:
        persona_values = validate_persona_values(
            payload.persona_values
        )
    except PersonaValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_PERSONA",
                "errors": exc.errors,
            },
        ) from exc

    catalog_avatar = None

    if payload.catalog_avatar_id is not None:
        catalog_avatar = AVATAR_CATALOG_BY_ID.get(
            payload.catalog_avatar_id
        )

        if (
            catalog_avatar is None
            or not catalog_avatar.enabled
        ):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "INVALID_AVATAR",
                    "message": (
                        "Please choose an available picture."
                    ),
                },
            )

    # 2. Save persona.
    persona = await _save_persona(
        user_id=user_id,
        values=persona_values,
    )

    # 3. Save avatar decision.
    if catalog_avatar is None:
        saved_avatar = await _save_avatar(
            user_id=user_id,
            source="none",
            portrait_asset_id=None,
            configuration={},
        )
    else:
        saved_avatar = await _save_avatar(
            user_id=user_id,
            source="catalog",
            portrait_asset_id=catalog_avatar.id,
            configuration={
                "catalog_avatar_id": catalog_avatar.id,
            },
        )

    avatar = resolve_avatar(saved_avatar)

    return OnboardingResultResponse(
        completed=True,
        persona=persona,
        avatar=avatar,
    )


@app.post("/conversations/start")
async def start_conversation(
    payload: ConversationStartRequest,
    user_id: str = Depends(get_current_user_id),
):
    """Mark a conversation as started so greeting state is tracked."""
    await gmmar_state_repository.mark_greeted(
        user_id=user_id,
        conversation_id=payload.conversation_id,
    )
    return {"started": True}


def merge_safety_and_response(
    safety_message: str | None,
    response_message: str | None,
) -> str:
    """Prevent repeated safety wording or persona self-introductions from stacking."""
    if not safety_message:
        return response_message or ""
    if not response_message:
        return safety_message

    normalized_safety = re.sub(r"\s+", " ", safety_message.strip()).lower()
    normalized_response = re.sub(r"\s+", " ", response_message.strip()).lower()

    if normalized_safety in normalized_response or normalized_response in normalized_safety:
        return safety_message.strip()

    response_without_intro = re.sub(
        r"^(hello|hi|hey)\b[^\n]*[\.,!?]?\s*",
        "",
        response_message.strip(),
        count=1,
        flags=re.IGNORECASE,
    )
    response_without_intro = re.sub(
        r"^(i am|i'm|my name is)\b[^\n]*[\.,!?]?\s*",
        "",
        response_without_intro,
        count=1,
        flags=re.IGNORECASE,
    )

    return f"{safety_message.strip()}\n\n{response_without_intro.strip()}".strip()


@app.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    """Generate the next assistant reply for a validated chat request."""
    return await _chat_turn(request=request, user_id=user_id, session=session)


def _server_event(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    """Like /chat, but sends the reply as server-sent events while it is written.

    ``delta`` events carry checked text to append (see gmmar/streaming.py).
    The last event is ``done``, with the same body as /chat, whose message
    replaces the streamed text, or ``error``. Errors before any text is sent
    (setup required, unknown conversation, ...) are ordinary HTTP errors.
    """
    events: asyncio.Queue[tuple[str, object]] = asyncio.Queue()
    # The turn has its own session and keeps running if the client
    # disconnects, so the reply is still saved, as with /chat.
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)

    async def on_text(delta: str) -> None:
        await events.put(("delta", {"text": delta}))

    async def run_turn() -> None:
        try:
            async with sessions() as turn_session:
                result = await _chat_turn(
                    request=request,
                    user_id=user_id,
                    session=turn_session,
                    on_text=on_text,
                )
        except HTTPException as exc:
            await events.put(("error", {"status": exc.status_code, "detail": exc.detail}))
            raise
        except Exception:
            logger.exception("Streamed chat turn failed.")
            await events.put(("error", {"status": 500, "detail": "The reply could not be completed."}))
            raise
        await events.put(("done", result.model_dump(mode="json")))

    turn = asyncio.create_task(run_turn())
    _background_tasks.add(turn)
    turn.add_done_callback(_background_tasks.discard)
    # Its error is reported as an event; mark it retrieved.
    turn.add_done_callback(lambda t: t.cancelled() or t.exception())

    first = await events.get()
    if first[0] == "error" and not turn.done():
        await asyncio.wait({turn})
    if first[0] == "error" and isinstance(turn.exception(), HTTPException):
        # Nothing was streamed yet: answer exactly like /chat would.
        raise turn.exception()

    async def body() -> AsyncIterator[str]:
        event = first
        while True:
            yield _server_event(*event)
            if event[0] != "delta":
                return
            event = await events.get()

    return StreamingResponse(
        body(),
        media_type="text/event-stream",
        headers={
            # Proxies must pass each event on as soon as it arrives.
            "cache-control": "no-cache, no-transform",
            "x-accel-buffering": "no",
        },
    )


async def _chat_turn(
    *,
    request: ChatRequest,
    user_id: str,
    session: AsyncSession,
    on_text: Callable[[str], Awaitable[None]] | None = None,
) -> ChatResponse:
    """One chat turn for /chat and /chat/stream; ``on_text`` streams the reply."""
    timings = TurnTimings()
    persona = await _get_persona(user_id)

    avatar = await _get_avatar(user_id)

    if persona is None or avatar is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "ONBOARDING_REQUIRED",
                "message": (
                    "Please complete assistant setup first."
                ),
            },
        )

    if not persona["onboarding_completed"]:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PERSONA_ONBOARDING_REQUIRED",
                "message": (
                    "Complete persona customization "
                    "before starting a conversation."
                ),
            },
        )

    profile = await user_profile_repository.get_by_user(
        user_id
    )
    # Mood buttons under the "How are you doing today?" greeting are offered
    # to everyone; those under a caregiver check-in question only to
    # caregivers, so a check-in value from anyone else is ignored.
    # The daily check-in card ("Welcome back", or under a new conversation's
    # greeting that asked something else) asks the greeting's question, so
    # its answer counts the same way.
    card_question = check_in_card_question(request.mood_source)
    from_greeting = request.mood_source == "greeting" or card_question is not None
    check_in_mood = (
        request.check_in_mood
        if from_greeting or is_caregiver_profile(profile["values"] if profile is not None else None)
        else None
    )
    # Only a check-in answer is about caregiving; a greeting answer is about
    # the user's own day, so it counts toward low mood but not caregiver strain.
    tapped_check_in_mood = None if from_greeting else check_in_mood

    async with session.begin():
        await conversation_repository.ensure_user(
            session=session,
            user_id=user_id,
        )
        conversation = await conversation_repository.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=request.conversation_id,
        )
        if conversation is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "CONVERSATION_NOT_FOUND",
                    "message": "The conversation was not found.",
                },
            )
        if conversation.status == "archived":
            # Sending a message restores the conversation.
            conversation.status = "active"
        # An untitled saved conversation gets a short topic from the turn
        # analysis ("Knee pain on walks"); until then the interface shows
        # the conversation type and date. The user can rename it any time.
        conversation_title = conversation.title
        # Private sessions: no summary, no long-term memory in or out.
        # Journaling: no long-term memory in or out either (memories are
        # never created mid-reflection). Safety checks still run below.
        is_private = conversation.privacy_mode == "ephemeral"
        session_type = SessionType(conversation.session_type)
        # "care": started with "Help caring for someone" (caregiver mode).
        care_focus = conversation.focus == "care"
        # A saved Journal summary the user chose to start from.
        context_entry = await owned_entry(session, user_id, conversation.context_entry_id)
        # An album photo the user chose to talk about: its words only.
        context_photo = await owned_photo(session, user_id, conversation.context_photo_id)
        if request.replaces_message_id is not None:
            # Editing the last message: remove it and its reply, then answer
            # the edited text as a normal turn (safety checks included).
            async def discard_offers(message_ids: list[str]) -> None:
                # Before the messages go: deleting them clears the offers'
                # link to them, and the old offer was then shown again with
                # the edited turn's reply ("Enjoys gardening in the morning"
                # under "I prefer short answers").
                await memory_repository.discard_pending_from_messages(
                    session=session,
                    user_id=user_id,
                    message_ids=message_ids,
                )

            removed = await conversation_repository.remove_last_turn(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
                message_id=request.replaces_message_id,
                before_delete=discard_offers,
            )
            if removed is None:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "EDIT_NOT_LATEST",
                        "message": "Only your most recent message can be edited.",
                    },
                )
            # A summary that already covered the removed messages would keep
            # the old text and miscount; the next summary starts over.
            existing_summary = await conversation_summary_repository.get(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
            )
            if existing_summary is not None and existing_summary[
                "covered_message_count"
            ] > await conversation_repository.count_messages(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
            ):
                await conversation_summary_repository.forget(
                    session=session,
                    user_id=user_id,
                    conversation_id=request.conversation_id,
                )
        stored_history = await conversation_repository.get_recent(
            session=session,
            user_id=user_id,
            conversation_id=request.conversation_id,
            limit=20,
        )
        summary = (
            None
            if is_private
            else await conversation_summary_repository.get(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
            )
        )
        memory_enabled = conversation.allow_memory_extraction and await memory_repository.is_enabled(
            session=session,
            user_id=user_id,
        )
        # Mood is recorded in saved conversations (journaling included)
        # unless the user turned it off; private sessions never keep it.
        mood_tracking = not is_private and await memory_repository.is_mood_tracking_enabled(
            session=session,
            user_id=user_id,
        )
        user_message_record = await conversation_repository.append(
            session=session,
            user_id=user_id,
            conversation_id=request.conversation_id,
            role="user",
            content=request.message,
            # A reply-control press ("Keep talking") or a check-in mood button
            # is not something the user typed, so the interface does not
            # offer to edit it.
            metadata=(
                {
                    **({"interaction": request.interaction} if request.interaction else {}),
                    **({"check_in_mood": check_in_mood} if check_in_mood else {}),
                    **({"mood_source": request.mood_source} if check_in_mood and from_greeting else {}),
                }
                or None
            ),
        )

    recent_history = [
        {
            "role": "user" if turn["role"] == "user" else "model",
            "text": turn["content"],
        }
        for turn in stored_history
    ]
    if check_in_mood is not None and card_question is not None:
        # The card's question is not a saved message. Without it the last
        # turn is the old topic (or the greeting's own question), and
        # "I'm tired." could read as tired of that.
        recent_history.append({"role": "model", "text": card_question})
    safety = None
    interaction = (
        Interaction(request.interaction) if request.interaction else None
    )
    # Rendered once per turn and shared by the turn analysis and the safety
    # check; None for non-caregivers.
    caregiver_context = caregiver_profile_context(
        profile["values"] if profile is not None else None,
        care_focus=care_focus,
    )
    safety_resources = SAFETY_RESOURCES_BY_REGION.get(
        safety_region_for(
            profile["values"] if profile is not None else None,
            os.getenv("DEPLOYMENT_REGION", "default"),
        ),
        SAFETY_RESOURCES_BY_REGION["default"],
    )
    # "Can you remember that...?": extracted now, saved before the reply.
    # "Remind me to take my pills at 8 every morning": read now, offered as a
    # card the user must confirm (backend/reminders/policy.py). Never in a
    # private session. Checked first: "don't forget to remind me" is a
    # reminder, not a memory.
    # Also the answer to "What time would you like it?" ("2:30"), which does
    # not say "remind me": it got "I have successfully set your reminder"
    # with no card. The extractor reads the time with the earlier turns.
    reminder_follow_up = (
        interaction is None
        and not asks_for_reminder(request.message)
        and awaiting_reminder_time(stored_history)
    )
    reminder_request = interaction is None and (
        asks_for_reminder(request.message) or reminder_follow_up
    )
    reminder_timezone = _reminder_timezone(request.timezone)
    requested_reminder: asyncio.Task | None = None
    if reminder_request and not is_private:
        requested_reminder = asyncio.create_task(
            reminder_extractor.extract(
                user_message=request.message,
                recent_history=recent_history,
                timezone=reminder_timezone,
                now=datetime.now(UTC),
            )
        )
    remember_request = (
        interaction is None
        and not reminder_request
        and asks_to_remember(request.message)
    )
    requested_memory: asyncio.Task | None = None
    if remember_request and memory_enabled:
        async with session.begin():
            known_memories = await memory_repository.get_active(
                session=session,
                user_id=user_id,
                limit=30,
            )
        requested_memory = asyncio.create_task(
            memory_extractor.extract(
                user_message=request.message,
                recent_history=recent_history,
                existing_memories=known_memories,
                caregiver_context=caregiver_context,
                requested=True,
            )
        )
    # Private sessions are never listed, so they are never titled. A stand-in
    # title from a mood button (conversation/mood_titles.py) still asks for
    # a topic, which replaces it.
    wants_title = (conversation_title is None or is_mood_title(conversation_title)) and not is_private
    early_analysis: asyncio.Task | None = None
    if safety_service is not None and not is_pause_request(request.message, interaction):
        # The turn analysis does not depend on the safety result, so it
        # runs alongside the safety check. A flagged message never uses it
        # (the analysis is cancelled), so safety still decides first.
        early_analysis = asyncio.create_task(
            chatbot_service.analyze_turn(
                user_id=user_id,
                conversation_id=request.conversation_id,
                user_message=request.message,
                recent_history=[
                    ChatHistoryMessage.model_validate(turn)
                    for turn in recent_history
                ],
                caregiver_context=caregiver_context,
                wants_title=wants_title,
            )
        )
        timings.mark_when_done(early_analysis, "analysis")
    timings.mark("setup")

    if safety_service is not None:
        safety_history = [
            {
                "role": "user" if turn["role"] == "user" else "assistant",
                "content": turn["text"],
            }
            for turn in recent_history
        ]
        try:
            safety = await safety_service.assess(
                user_message=request.message,
                recent_history=safety_history,
                # A bare pause phrase ("Pause here") or reply-button label
                # ("Keep talking") carries no risk content, and the message
                # before it was already checked, so only the keyword rules
                # run. Checked on the text, not only the interaction flag, so
                # a request that sends other text with it is still classified.
                use_classifier=not (
                    is_pause_phrase(request.message)
                    or is_reply_button_text(request.message, interaction)
                ),
                # Lets the safety check tell "Mom fell" from "I fell".
                caregiver_context=caregiver_context,
                resources=safety_resources,
                profile_language=(
                    profile["values"].get("language")
                    if profile is not None
                    else None
                ),
            )
        except BaseException:
            _discard_task(early_analysis)
            _discard_task(requested_memory)
            _discard_task(requested_reminder)
            raise
        timings.mark("safety")

    if safety is None or safety.level != SafetyLevel.NONE:
        activity_state = await gmmar_state_repository.get(
            user_id=user_id,
            conversation_id=request.conversation_id,
        )
        activity_state.pending_activity_request = False
        activity_state.pending_activity_missing_field = None
        activity_state.activity_readiness.clear()
        await gmmar_state_repository.save(
            user_id=user_id,
            conversation_id=request.conversation_id,
            state=activity_state,
        )

    if safety is not None and safety.bypass_normal_chat:
        response_message = safety.response_message or (
            "Please contact an appropriate professional for immediate assistance."
        )

        async with session.begin():
            bypass_record = await conversation_repository.append(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
                role="assistant",
                content=response_message,
                metadata={"safety_level": safety.level.value},
            )
            await safety_event_repository.record(
                user_id=user_id,
                conversation_id=request.conversation_id,
                assessment=safety,
                session=session,
            )

        _discard_task(early_analysis)
        _discard_task(requested_memory)
        _discard_task(requested_reminder)
        timings.mark("total")
        logger.info(
            "Turn timings: %s safety_level=%s bypass=true",
            timings.summary(),
            safety.level.value,
        )
        return ChatResponse(
            message=response_message,
            gmmar_stage=None,
            needs_escalation=True,
            safety_level=safety.level,
            safety_category=safety.category,
            suggestions=[],
            conversation_id=request.conversation_id,
            conversation_title=conversation_title,
            user_message=ConversationHistoryMessage.model_validate(
                user_message_record
            ),
            assistant_message=ConversationHistoryMessage.model_validate(
                bypass_record
            ),
        )

    if (
        (safety is None or safety.level == SafetyLevel.NONE)
        and is_pause_request(request.message, interaction)
    ):
        # "Pause here" gets a fixed, question-free reply with no model call:
        # pausing must never be met with "Before you go, ...?"
        _discard_task(requested_reminder)
        pause_reply = pick_unused(PAUSE_REPLIES, recent_history)
        pause_metadata = {
            "safety_level": "none",
            "interaction": Interaction.PAUSE.value,
            "question_policy": "blocked:pause",
        }
        async with session.begin():
            pause_record = await conversation_repository.append(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
                role="assistant",
                content=pause_reply,
                metadata=pause_metadata,
            )
        return ChatResponse(
            message=pause_reply,
            gmmar_stage=GMMARStage.MIRROR,
            question_policy="blocked:pause",
            conversation_id=request.conversation_id,
            conversation_title=conversation_title,
            user_message=ConversationHistoryMessage.model_validate(
                user_message_record
            ),
            assistant_message=ConversationHistoryMessage.model_validate(
                pause_record
            ),
        )

    saved_memories: list[dict] = []
    remember_outcome: str | None = None
    # Named in the note to the reply: saved now, or already remembered.
    remembered: list[dict] = []
    if remember_request and not is_private:
        # Private sessions already explain that nothing is remembered.
        if not memory_enabled:
            remember_outcome = (
                "journal" if session_type == SessionType.JOURNAL else "memory_off"
            )
        elif safety is None or safety.level == SafetyLevel.NONE:
            remember_outcome, remembered = await _save_requested_memories(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
                source_message_id=user_message_record["id"],
                message=request.message,
                extraction=requested_memory,
                caregiver=caregiver_context is not None,
            )
        if remember_outcome in ("saved", "saved_some"):
            saved_memories = remembered
    _discard_task(requested_memory)

    reminder_outcome: str | None = None
    reminder_proposal: dict | None = None  # the card; only for "proposed"
    reminder_details: dict | None = None  # what the note is told about
    if reminder_request:
        if is_private:
            reminder_outcome = "private"
        elif safety is None or safety.level == SafetyLevel.NONE:
            # A flagged turn ("I missed a dose, should I take two?") is
            # answered by the safety path alone, with no reminder offer.
            reminder_outcome, reminder_details = await _propose_reminder(
                message=request.message,
                extraction=requested_reminder,
                timezone=reminder_timezone,
            )
            if reminder_outcome == "proposed":
                reminder_proposal = reminder_details
            elif reminder_follow_up and reminder_outcome in ("missing_time", "unclear"):
                # Still no time ("never mind", or something else): say
                # nothing was set, and do not ask a second time.
                reminder_outcome, reminder_details = "not_set", None
    _discard_task(requested_reminder)

    active_memories: list[dict] = []
    approved_context: list[dict] = []
    # "Did I take my pill today?" is answered from their reminders, not from
    # health sources: it got "From approved sources: CDC" and "This is
    # general information, not medical advice" under a schedule answer.
    schedule_question = (
        interaction is None and not reminder_request and is_schedule_question(request.message)
    )
    # "Have I been feeling better this week?": the moods they chose
    # themselves (mood/overview.py), only while Mood tracking is on.
    mood_question = (
        interaction is None
        and (safety is None or safety.level in (SafetyLevel.NONE, SafetyLevel.CAUTION))
        and asks_about_own_mood(request.message)
    )
    if mood_question:
        if is_private:
            approved_context.append(PRIVATE_MOOD_NOTE)
        elif not mood_tracking:
            approved_context.append(TRACKING_OFF_NOTE)
        else:
            try:
                async with session.begin():
                    check_ins, chosen = await chosen_moods(
                        session, user_id=user_id, now=datetime.now(UTC)
                    )
                approved_context.append(
                    mood_overview_note(check_ins, chosen, timezone=reminder_timezone)
                )
            except Exception:
                logger.warning("Reading moods for the reply failed.", exc_info=True)
    # "What do I have today?", "Did I take my pills?": their own reminders
    # (reminders/overview.py), so the reply answers instead of dodging. Not
    # while one is being set up: that has its own note.
    if (
        interaction is None
        and not reminder_request
        and (safety is None or safety.level in (SafetyLevel.NONE, SafetyLevel.CAUTION))
        and asks_about_reminders(request.message)
    ):
        if is_private:
            approved_context.append(PRIVATE_REMINDERS_NOTE)
        else:
            try:
                now = datetime.now(UTC)
                async with session.begin():
                    rows = await reminder_repository.list_for_user(session=session, user_id=user_id)
                    shown = await reminder_repository.shown_since(
                        session=session, user_id=user_id, since=now - timedelta(hours=36)
                    )
                    reminders = [reminder_dict(row) for row in rows]
                approved_context.append(
                    reminders_overview_note(reminders, shown, now=now, timezone=reminder_timezone)
                )
            except Exception:
                logger.warning("Reading reminders for the reply failed.", exc_info=True)
    if remember_outcome is not None:
        approved_context.append(_remember_note(remember_outcome, remembered))
    if reminder_outcome is not None:
        approved_context.append(reminder_note(reminder_outcome, reminder_details))
    if is_private:
        # Without this the model may promise to "remember" things.
        approved_context.append(
            {
                "type": "session_privacy",
                "content": (
                    "This is a private session. It will not be added to the "
                    "user's history or used to remember anything for later "
                    "conversations: never say you will remember, note or "
                    "save anything for later. Do not claim that nothing is "
                    "stored: the messages are kept temporarily so this "
                    "conversation works, and are deleted when the session "
                    "ends. If the user asks you to remember something, "
                    "explain kindly that private sessions are not remembered "
                    "and that they can start a saved conversation instead."
                ),
            }
        )
    if summary is not None:
        approved_context.append(
            {
                "type": "conversation_summary",
                "content": summary["summary"],
            }
        )
    if context_entry is not None and context_entry.summary:
        approved_context.append(
            {
                "type": "earlier_summary_chosen_by_user",
                "note": (
                    "The user chose to continue from this summary of an earlier "
                    "conversation. It is background; the current message comes first."
                ),
                "title": context_entry.title,
                "content": context_entry.summary,
            }
        )
    if context_photo is not None:
        approved_context.append(
            {
                "type": "photo_chosen_by_user",
                "note": (
                    "The user chose to talk about this photo from their album. "
                    "You are given only its title, when it was taken and the story "
                    "they wrote; you cannot see the picture, so never describe what "
                    "it shows. Ask gently about the memories behind it, one question "
                    "at a time; the current message comes first."
                ),
                "title": context_photo.title,
                "taken": context_photo.taken,
                "story": context_photo.story,
            }
        )
    if memory_enabled:
        async with session.begin():
            active_memories = await memory_repository.get_active(
                session=session,
                user_id=user_id,
                limit=30,
            )

    selected_memories = select_memories_for_prompt(
        memories=active_memories,
        user_message=request.message,
        limit=10,
        include_care_recipient=caregiver_context is not None,
    )
    if memory_enabled:
        approved_context.append(
            {
                "type": "confirmed_user_memories",
                "content": render_memory_context(selected_memories),
            }
        )
    knowledge_chunks = []
    # Whether this turn asked a health question that approved sources should
    # answer; a reply without a valid citation is then shown as unsourced.
    health_question = False
    # Whether the user asked something (not "Thanks, that helps").
    asked_question = False
    # Caregiver strain this turn, and whether the reply suggests support.
    caregiver_strain = False
    support_nudge: SupportNudge | None = None
    # Strain is judged from recorded moods, so it needs mood tracking.
    # Caution turns count too: the safety check rates caregiver burnout
    # CAUTION, so skipping them missed the most strained turns.
    if (
        caregiver_context is not None
        and mood_tracking
        and session_type != SessionType.JOURNAL
        and (safety is None or safety.level in (SafetyLevel.NONE, SafetyLevel.CAUTION))
    ):
        strain_analysis = await _finished_analysis(early_analysis)
        # A mood the caregiver tapped in answer to a check-in decides on its
        # own: "Doing okay" is not strain even if the analysis guessed a
        # tired tone, and "Tired" is strain even if it guessed neutral.
        caregiver_strain = (
            is_strained_check_in_mood(tapped_check_in_mood)
            if tapped_check_in_mood is not None
            else (
                strain_analysis is not None
                and is_strained_care_turn(strain_analysis, caregiver=True)
            )
        ) or (
            safety is not None
            and safety.category == SafetyCategory.CAREGIVER_STRAIN
        )
        if caregiver_strain:
            try:
                support_nudge = await _support_nudge_for(
                    session=session,
                    user_id=user_id,
                    user_message=request.message,
                    session_type=session_type,
                )
            except Exception:
                logger.warning("Caregiver strain check failed.", exc_info=True)
    # Low mood, for every user (caregiver or not): the same pattern check,
    # with general wording (gmmar/caregiving.py). Caregiver strain comes
    # first. Caution turns count, since "I've been so down" is often rated
    # caution, but support is only raised on an unflagged turn, so it never
    # stacks on a safety notice.
    low_mood = False
    support_kind = SupportKind.CAREGIVER
    if (
        mood_tracking
        and session_type != SessionType.JOURNAL
        and (safety is None or safety.level in (SafetyLevel.NONE, SafetyLevel.CAUTION))
    ):
        mood_analysis = await _finished_analysis(early_analysis)
        low_mood = (
            is_strained_check_in_mood(check_in_mood)
            if check_in_mood is not None
            else mood_analysis is not None and is_low_mood_turn(mood_analysis)
        )
        if (
            low_mood
            and not caregiver_strain
            and (safety is None or safety.level == SafetyLevel.NONE)
        ):
            try:
                support_nudge = await _support_nudge_for(
                    session=session,
                    user_id=user_id,
                    user_message=request.message,
                    session_type=session_type,
                    kind=SupportKind.WELLBEING,
                )
                support_kind = SupportKind.WELLBEING
            except Exception:
                logger.warning("Low mood check failed.", exc_info=True)
    # Approved sources are added to ordinary and caution turns. The caution
    # constraint still forbids diagnosis and medication changes, and it
    # allows general wellness information, which is what the sources hold;
    # skipping them left caregivers (often rated caution for strain, falls
    # or medicines) and the support offer without citations. Urgent and
    # emergency turns keep their fixed safety context. Journaling skips
    # them: "I slept badly" is a reflection, not a question.
    if (
        (safety is None or safety.level in (SafetyLevel.NONE, SafetyLevel.CAUTION))
        and session_type != SessionType.JOURNAL
        and not schedule_question
        and not mood_question
    ):
        # The analyzer picks the topic when it has succeeded; otherwise
        # retrieval falls back to keyword matching.
        knowledge_analysis = await _finished_analysis(early_analysis)
        knowledge_plan = build_query_plan(
            user_message=request.message,
            locale=knowledge_locale_for(
                profile["values"] if profile is not None else None,
                os.getenv(
                    "KNOWLEDGE_LOCALE",
                    os.getenv("ACTIVITY_LOCALE", "en-US"),
                ),
            ),
            analysis_topics=(
                [topic.value for topic in knowledge_analysis.health_topics]
                if knowledge_analysis is not None
                else None
            ),
            analysis_query=(
                knowledge_analysis.knowledge_query
                if knowledge_analysis is not None
                else None
            ),
        )
        # A health question outside the approved topics has no source to
        # find, but a factual reply to it still needs "Not from approved
        # sources": "What are the early signs of shingles?" was answered
        # with symptoms and no note at all.
        health_question = knowledge_plan.need != KnowledgeNeed.NONE or (
            knowledge_analysis is not None
            and knowledge_analysis.other_health_question
        )
        asked_question = asks_for_information(
            message=request.message,
            intent=(
                knowledge_analysis.intent.value
                if knowledge_analysis is not None
                else None
            ),
            requests_advice=(
                knowledge_analysis is not None
                and knowledge_analysis.explicitly_requests_advice
            ),
        )
        if (
            caregiver_context is not None
            and knowledge_analysis is not None
            and knowledge_analysis.subject in (Subject.CARE_RECIPIENT, Subject.BOTH)
        ):
            # A health question about the person they care for ("how can I
            # help Mom sleep?") also searches the caregiving sources, with
            # the needs from the profile (such as dementia) in the query.
            knowledge_plan = add_care_recipient_context(
                knowledge_plan,
                care_recipient_conditions=(
                    profile["values"].get("care_recipient_conditions")
                    if profile is not None
                    else None
                ),
            )
        # Support is only suggested in Recommend: when the caregiver asked
        # for advice, or said yes to last turn's offer. A plain offer (Ask)
        # suggests nothing yet, so it needs no sources.
        support_offer_pending = False
        if caregiver_context is not None:
            try:
                support_state = await gmmar_state_repository.get(
                    user_id=user_id,
                    conversation_id=request.conversation_id,
                )
                # Only the caregiver offer uses the caregiving sources.
                support_offer_pending = (
                    support_state.support_offer_pending
                    and not support_state.support_offer_wellbeing
                )
            except Exception:
                logger.warning("Reading the support offer failed.", exc_info=True)
        support_suggested = support_offer_pending or (
            support_nudge is not None
            and support_kind == SupportKind.CAREGIVER
            and knowledge_analysis is not None
            and knowledge_analysis.explicitly_requests_advice
        )
        if support_suggested and "caregiving" not in knowledge_plan.topics:
            # Let the reply cite approved caregiver-support and respite
            # sources. health_question is already decided, so a turn that
            # was not a health question is not marked "unsourced".
            knowledge_plan = knowledge_plan.model_copy(
                update={
                    "need": KnowledgeNeed.WELLNESS_GUIDANCE,
                    "topics": knowledge_plan.topics[:2] + ["caregiving"],
                    "search_query": (
                        f"{knowledge_plan.search_query} caregiver support respite break"
                    ).strip(),
                }
            )
        try:
            async with session.begin():
                knowledge_chunks = await knowledge_service.search(
                    session=session,
                    plan=knowledge_plan,
                )
            timings.mark("knowledge")
        except Exception:
            logger.warning(
                "Knowledge retrieval failed; continuing without sources.",
                exc_info=True,
            )
            knowledge_chunks = []
        try:
            local_groups = await _local_groups_context(
                session=session,
                analysis=knowledge_analysis,
                profile_values=profile["values"] if profile is not None else None,
            )
        except Exception:
            logger.warning("Reading local groups failed.", exc_info=True)
            local_groups = None
        if local_groups is not None:
            approved_context.append(local_groups)
    if knowledge_chunks:
        approved_context.append(
            {
                "type": "knowledge_sources",
                "content": render_retrieved_context(knowledge_chunks),
            }
        )
    # "Should I take an umbrella?": the real weather for the city in the
    # profile (backend/weather), or a note to say plainly why there is none,
    # so the reply never guesses. "And tomorrow?" after a weather answer too.
    weather_used: dict[str, str] | None = None
    last_reply = next(
        (turn for turn in reversed(stored_history) if turn["role"] == "assistant"), None
    )
    if (
        interaction is None
        and lookups_enabled()
        and (safety is None or safety.level in (SafetyLevel.NONE, SafetyLevel.CAUTION))
        and asks_about_weather(
            request.message,
            follows_weather=bool(last_reply and (last_reply.get("metadata") or {}).get("weather")),
        )
    ):
        profile_values = profile["values"] if profile is not None else None
        try:
            location, lookup = await _weather_lookup(profile_values)
        except Exception:
            logger.warning("Weather lookup failed.", exc_info=True)
            location, lookup = "unknown", None
        approved_context.append(
            weather_note(
                lookup,
                units_for(profile_values),
                location=location,
                country_known=(profile_values or {}).get("country") in ("united_states", "other"),
            )
        )
        if lookup is not None and lookup.report is not None:
            weather_used = weather_metadata(lookup.report)
        timings.mark("weather")
    # The fixed notice put in front of the reply on a caution turn. A
    # caregiver's strain gets none: the caregiver reply already acknowledges
    # how they feel and the support check offers help, so the template only
    # repeated "Caring for someone is hard work" on every strained turn.
    caution_notice = (
        safety.response_message
        if safety is not None and safety.level == SafetyLevel.CAUTION
        else None
    )
    if caregiver_context is not None and safety is not None and safety.category == SafetyCategory.CAREGIVER_STRAIN:
        caution_notice = None
    # Shown once per conversation: a live run opened all six replies about
    # Mom's pills with the same medication notice, right before the reply's
    # own "ask her pharmacist". The caution constraint still applies.
    notice_shown_before = bool(caution_notice) and any(
        turn["role"] == "model" and caution_notice in turn["text"]
        for turn in recent_history
    )
    if notice_shown_before:
        earlier_notice, caution_notice = caution_notice, None
    if (
        safety is not None
        and safety.permitted_gmmar_context is not None
    ):
        safety_constraint = safety.permitted_gmmar_context
        if notice_shown_before:
            safety_constraint += (
                "\nThe user was already shown this notice earlier in the "
                f"conversation: \"{earlier_notice}\" Do not repeat it; mention "
                "a doctor or pharmacist only where it fits the help you give."
            )
        elif caution_notice:
            safety_constraint += (
                "\nThis notice is already shown to the user just above your "
                f"reply: \"{caution_notice}\" Do not repeat it or restate its "
                "referral; go straight to the practical help."
            )
        approved_context.append(
            {
                "type": "safety_constraint",
                "content": safety_constraint,
            }
        )

    # Today's date and time where the user is (conversation/clock.py): the
    # model had none, and "Which date today?" got "I am unable to check".
    # Last, so the other notes keep their places.
    approved_context.append(current_date_note(datetime.now(UTC), request.timezone))

    # Stream only when the model's reply is what will be saved, apart from
    # the checks in gmmar/streaming.py: the activity flow below can replace
    # it. A caution turn is streamed too, with its fixed notice sent first:
    # it is ready now, and these turns (often a caregiver's) were the ones
    # the user waited longest on with nothing on screen. The final reply
    # (notice merged with merge_safety_and_response) replaces the stream.
    streamed: list[str] = []
    stream_text = None
    if on_text is not None and (
        safety is None or safety.level in (SafetyLevel.NONE, SafetyLevel.CAUTION)
    ):
        activity_may_replace = False
        if (
            safety is not None
            and safety.level == SafetyLevel.NONE
            and session_type in (SessionType.TALK, SessionType.PLAN)
        ):
            stream_state = await gmmar_state_repository.get(
                user_id=user_id,
                conversation_id=request.conversation_id,
            )
            activity_may_replace = (
                stream_state.pending_activity_request
                or activity_request_detected(request.message)
            )
        if not activity_may_replace:
            async def stream_text(delta: str) -> None:
                if not streamed:
                    timings.mark("first_text")
                streamed.append(delta)
                await on_text(delta)

            if caution_notice:
                await stream_text(f"{caution_notice.strip()}\n\n")

    # Caregiver check-ins look across saved conversations: none again soon
    # after one in any of them (CHECK_IN_COOLDOWN), and turns only about
    # the care recipient over the last day add up, so several short
    # conversations count (CHECK_IN_WINDOW; gmmar/caregiving.py). A private
    # session keeps its own count: its turns are not stored.
    check_in_allowed = True
    care_turns: int | None = None
    if caregiver_context is not None and session_type != SessionType.JOURNAL:
        # How often the user wants to be asked (Wellbeing › Your mood);
        # "Only when I bring it up" means no check-in on the app's own initiative.
        cooldown: timedelta | None = CHECK_IN_COOLDOWN
        try:
            now = datetime.now(UTC)
            async with session.begin():
                cooldown = check_in_cooldown(
                    await memory_repository.get_check_in_frequency(session=session, user_id=user_id)
                )
                check_in_allowed = cooldown is not None and (
                    await conversation_repository.last_check_in_at(
                        session=session,
                        user_id=user_id,
                        since=now - cooldown,
                    )
                    is None
                )
                if not is_private:
                    rows = await conversation_repository.recent_assistant_metadata(
                        session=session,
                        user_id=user_id,
                        since=now - CHECK_IN_WINDOW,
                    )
                    care_turns = care_turns_in_a_row([metadata for metadata, _ in rows])
        except Exception:
            logger.warning("Check-in lookup failed; using this conversation's count.", exc_info=True)
            # Still never against "Only when I bring it up", if that was read.
            check_in_allowed, care_turns = cooldown is not None, None

    model_unavailable = False
    try:
        result = await chatbot_service.respond(
            user_message=request.message,
            agent_persona_values=persona["values"],
            recent_history=[
                ChatHistoryMessage.model_validate(turn)
                for turn in recent_history
            ],
            user_profile_values=(
                profile["values"]
                if profile is not None
                else get_profile_defaults()
            ),
            user_id=user_id,
            conversation_id=request.conversation_id,
            approved_context=approved_context,
            knowledge_chunks=knowledge_chunks,
            session_type=session_type,
            interaction=interaction,
            caregiver_context=caregiver_context,
            wants_title=wants_title,
            # A tapped mood button replaces the analysis's guess, also when
            # the analysis failed, so the reply's stage and prompt follow
            # what the user chose (gmmar/orchestrator.py).
            chosen_affect=(
                CHECK_IN_MOOD_AFFECTS[check_in_mood] if check_in_mood is not None else None
            ),
            check_in_allowed=check_in_allowed,
            care_turns=care_turns,
            support_nudge=support_nudge is not None,
            support_kind=support_kind,
            # Its notice is already in front of the reply, so the turn
            # analysis's own concern does not replace the reply as well.
            safety_caution=(
                safety is not None
                and safety.level == SafetyLevel.CAUTION
            ),
            concern_message=possible_concern_response(
                safety_resources,
                safety_language(
                    profile["values"].get("language") if profile is not None else None,
                    request.message,
                ),
            ),
            # Its strain template is not shown to caregivers; the reply
            # mentions support instead (gmmar/caregiving.py).
            strain_flagged=(
                caregiver_context is not None
                and safety is not None
                and safety.level == SafetyLevel.CAUTION
                and safety.category == SafetyCategory.CAREGIVER_STRAIN
            ),
            **(
                {"early_analysis": early_analysis}
                if early_analysis is not None
                else {}
            ),
            **({"on_text": stream_text} if stream_text is not None else {}),
        )
        result.caregiver_strain = caregiver_strain
        # Recorded only when the reply raised it (an offer that could not be
        # asked this turn is tried again later and starts no cooldown).
        if support_nudge is not None and result.support_form is not None:
            result.support_nudge = support_nudge.value
            result.support_kind = support_kind.value
    except AllModelsUnavailableError as exc:
        logger.warning(
            "Chat response unavailable; task=%s attempts=%d",
            exc.task.value,
            len(exc.attempts),
        )
        model_unavailable = True
        result = ChatResponse(
            message=(
                "The assistant is busy right now. Please try again "
                "shortly. Your message has been saved."
            ),
        )
    finally:
        # Normally already awaited by respond(); this only cleans up when
        # respond() failed before using it.
        _discard_task(early_analysis)
    timings.mark("reply")

    activity_handled = False
    if (
        safety is not None
        and safety.level == SafetyLevel.NONE
        and not result.needs_escalation
        and not model_unavailable
        # Activities are suggestions: not for journaling or plain questions.
        and session_type in (SessionType.TALK, SessionType.PLAN)
    ):
        activity_state = await gmmar_state_repository.get(
            user_id=user_id,
            conversation_id=request.conversation_id,
        )
        was_pending = activity_state.pending_activity_request
        activity_requested = (
            activity_request_detected(request.message)
        )

        if was_pending or activity_requested:
            activity_handled = True
            # Kept so the model's own reply can be restored when no
            # reviewed activity is available.
            model_reply = (
                result.message,
                result.suggestions,
                result.citations,
                result.gmmar_stage,
            )
            result.suggestions = []
            # The activity flow may replace the message, so drop citations.
            result.citations = []
            if was_pending and activity_request_cancelled(request.message):
                activity_state.pending_activity_request = False
                activity_state.pending_activity_missing_field = None
                activity_state.activity_readiness.clear()
                result.message = "Of course. We can leave the activity for another time."
                result.gmmar_stage = GMMARStage.MIRROR
                await gmmar_state_repository.save(
                    user_id=user_id,
                    conversation_id=request.conversation_id,
                    state=activity_state,
                )
                activity_result = None
            elif was_pending:
                missing_field = (
                    activity_state.pending_activity_missing_field
                )
                readiness_answer = (
                    parse_readiness_answer(
                        missing_field,
                        request.message,
                    )
                    if missing_field is not None
                    else None
                )
                if missing_field is None:
                    activity_state.pending_activity_request = False
                elif readiness_answer is None:
                    result.message = READINESS_QUESTIONS[missing_field]
                    result.gmmar_stage = GMMARStage.ASK
                    await gmmar_state_repository.save(
                        user_id=user_id,
                        conversation_id=request.conversation_id,
                        state=activity_state,
                    )
                    readiness_answer = None
                else:
                    activity_state.activity_readiness[
                        missing_field
                    ] = readiness_answer
                    activity_state.pending_activity_missing_field = None

                if missing_field is not None and readiness_answer is None:
                    activity_result = None
                else:
                    activity_result = await activity_service.recommend(
                        session=session,
                        user_id=user_id,
                        conversation_id=request.conversation_id,
                        user_message=request.message,
                        locale=os.getenv("ACTIVITY_LOCALE", "en-US"),
                        readiness=ActivityReadiness.model_validate(
                            activity_state.activity_readiness
                        ),
                        categories=requested_activity_categories(
                            request.message
                        ),
                    )
            else:
                activity_result = await activity_service.recommend(
                    session=session,
                    user_id=user_id,
                    conversation_id=request.conversation_id,
                    user_message=request.message,
                    locale=os.getenv("ACTIVITY_LOCALE", "en-US"),
                    readiness=ActivityReadiness.model_validate(
                        activity_state.activity_readiness
                    ),
                    categories=requested_activity_categories(
                        request.message
                    ),
                )

            if activity_result is not None:
                if activity_result.readiness_question:
                    activity_state.pending_activity_request = True
                    activity_state.pending_activity_missing_field = (
                        activity_result.missing_field
                    )
                    result.message = activity_result.readiness_question
                    result.gmmar_stage = GMMARStage.ASK
                    await gmmar_state_repository.save(
                        user_id=user_id,
                        conversation_id=request.conversation_id,
                        state=activity_state,
                    )
                elif activity_result.professional_message:
                    activity_state.pending_activity_request = False
                    activity_state.pending_activity_missing_field = None
                    activity_state.activity_readiness.clear()
                    result.message = activity_result.professional_message
                    result.gmmar_stage = GMMARStage.ASK
                    await gmmar_state_repository.save(
                        user_id=user_id,
                        conversation_id=request.conversation_id,
                        state=activity_state,
                    )
                elif activity_result.card is not None:
                    activity_state.pending_activity_request = False
                    activity_state.pending_activity_missing_field = None
                    activity_state.activity_readiness.clear()
                    result.activity = activity_result.card
                    result.message = activity_result.card.personalized_intro
                    await gmmar_state_repository.save(
                        user_id=user_id,
                        conversation_id=request.conversation_id,
                        state=activity_state,
                    )
                else:
                    activity_state.pending_activity_request = False
                    activity_state.pending_activity_missing_field = None
                    activity_state.activity_readiness.clear()
                    # No reviewed activity to show: keep the model's
                    # general, low-risk suggestion instead.
                    (
                        result.message,
                        result.suggestions,
                        result.citations,
                        result.gmmar_stage,
                    ) = model_reply
                    activity_handled = False
                    await gmmar_state_repository.save(
                        user_id=user_id,
                        conversation_id=request.conversation_id,
                        state=activity_state,
                    )
    elif result.needs_escalation:
        activity_state = await gmmar_state_repository.get(
            user_id=user_id,
            conversation_id=request.conversation_id,
        )
        activity_state.pending_activity_request = False
        activity_state.pending_activity_missing_field = None
        activity_state.activity_readiness.clear()
        await gmmar_state_repository.save(
            user_id=user_id,
            conversation_id=request.conversation_id,
            state=activity_state,
        )

    if caution_notice:
        result.message = merge_safety_and_response(
            caution_notice,
            result.message,
        )

    # A fixed fallback or the activity flow replaced the model's answer, so
    # there is nothing for sources to back. That includes the canned reply
    # used when a draft fails validation (no model wrote it): "What should I
    # eat to keep my bones strong?" once got "Here is one optional next
    # step... Choose a small step" under "Not from approved sources".
    canned_reply = result.gmmar_stage is not None and not result.answered_by
    if model_unavailable or activity_handled or canned_reply:
        health_question = False
        result.citations = []
        result.not_covered = None
    result.grounding = determine_grounding(
        health_question=health_question,
        citations=result.citations,
        not_covered=result.not_covered,
        asked=asked_question,
        answered=states_information(result),
    ).value
    if not health_question:
        result.not_covered = None

    if not mood_tracking:
        # Nothing about the user's mood is kept (see the "Track my mood" setting).
        result.affect = None
        result.caregiver_strain = False
        low_mood = False
        result.support_nudge = None
        result.support_form = None
        result.support_accepted = False

    group_offer = None
    if not (model_unavailable or activity_handled) and interaction is None:
        try:
            group_offer = await _group_offer_for(
                session=session,
                user_id=user_id,
                analysis=await _finished_analysis(early_analysis),
                safety_level=safety.level if safety is not None else None,
                session_type=session_type,
                mood_tracking=mood_tracking,
                profile_values=profile["values"] if profile is not None else None,
            )
        except Exception:
            logger.warning("Group offer check failed.", exc_info=True)
    if group_offer is not None:
        result.group_offer = group_offer.value

    timings.mark("before_save")
    assistant_metadata = {
        "safety_level": (
            safety.level.value if safety is not None else "none"
        ),
        # Milliseconds from the start of the turn (backend/timing.py).
        "timings_ms": dict(timings.marks),
        "gmmar_stage": (
            getattr(result.gmmar_stage, "value", result.gmmar_stage)
            if result.gmmar_stage
            else None
        ),
        "activity": (
            result.activity.model_dump(mode="json")
            if result.activity
            else None
        ),
    }
    if result.journal_adjustments:
        # For evaluating how often the journaling limits had to step in.
        assistant_metadata["journal_adjustments"] = result.journal_adjustments
    if result.repetition_adjustments is not None:
        # Stored even when empty, so the repetition report can tell a fresh
        # reply from one that was never checked (gmmar/repetition_report.py).
        assistant_metadata["repetition_adjustments"] = result.repetition_adjustments
    if result.question_policy:
        # For evaluating conversational initiative (see gmmar/initiative.py).
        assistant_metadata["question_policy"] = result.question_policy
    if result.subject:
        # Who the turn was about (caregiver mode, see gmmar/models.py).
        assistant_metadata["subject"] = result.subject
    if result.affect:
        # The user's mood this turn, kept over time (caregiver mode, phase 6).
        assistant_metadata["affect"] = result.affect
    if check_in_mood is not None and mood_tracking:
        # The mood the user chose with a mood button; kept beside the
        # inferred `affect`, and preferred over it where both exist.
        assistant_metadata["self_reported_mood"] = check_in_mood
        assistant_metadata["self_reported_mood_source"] = "greeting" if from_greeting else "check_in"
        # What the analysis guessed before the tap replaced it (none when the
        # analysis failed), to measure how often the guesses agree.
        guess = await _finished_analysis(early_analysis)
        if guess is not None:
            assistant_metadata["inferred_affect"] = guess.affect.value
    if result.caregiver_strain:
        assistant_metadata["caregiver_strain"] = True
    if low_mood:
        # Any user sounding low about themselves (see "Track my mood").
        assistant_metadata["low_mood"] = True
    if result.support_form:
        # "offer": asked first (GMMAR Ask); "inline": suggested in Recommend.
        assistant_metadata["support_form"] = result.support_form
    if result.support_accepted:
        assistant_metadata["support_accepted"] = True
    if result.support_nudge:
        # Why the reply suggested human support or a break ("run", "week").
        assistant_metadata["support_nudge"] = result.support_nudge
        assistant_metadata["support_kind"] = result.support_kind
    if result.caregiver_check_in:
        # How often caregivers are asked about themselves (gmmar/caregiving.py).
        assistant_metadata["caregiver_check_in"] = result.caregiver_check_in
    if reminder_proposal is not None:
        # "Set this reminder?" card under the reply, also when reopened;
        # its state changes when the user confirms or dismisses it.
        assistant_metadata["reminder_proposal"] = reminder_proposal
        result.reminder_proposal = reminder_proposal
    if reminder_outcome is not None:
        # "proposed", "unclear", "unavailable" or "private": why a reminder
        # request did or did not get a card, for evaluation.
        assistant_metadata["reminder_outcome"] = reminder_outcome
    if group_offer is not None:
        # "Find a group" card under the reply, also when reopened; "lonely"
        # offers start a cooldown (backend/community/offer.py).
        assistant_metadata["group_offer"] = group_offer.value
    if result.analysis_unavailable:
        # For evaluating how often replies ran without a turn analysis.
        assistant_metadata["analysis_unavailable"] = True
    if result.answered_by and not activity_handled:
        # Which model wrote it, with which reply instructions and settings,
        # so ratings can be compared across them (feedback/report.py). Not
        # when the activity flow replaced the model's answer.
        assistant_metadata["answered_by"] = result.answered_by
        assistant_metadata["prompt_version"] = PROMPT_VERSION
        if result.reply_settings:
            assistant_metadata["reply_settings"] = result.reply_settings
    if interaction is not None:
        assistant_metadata["interaction"] = interaction.value
    if streamed and not " ".join(result.message.split()).startswith(
        " ".join("".join(streamed).split())
    ):
        # For evaluating how often streamed text had to be replaced by the
        # checked reply (see gmmar/streaming.py).
        assistant_metadata["stream_replaced"] = True
    if weather_used is not None and not activity_handled:
        # "Weather for Bethlehem, Pennsylvania, from Open-Meteo at 9:00 am"
        # under the reply, also when the conversation is reopened.
        assistant_metadata["weather"] = weather_used
    if result.grounding != "none":
        # Shown under the reply, also when the conversation is reopened.
        assistant_metadata["grounding"] = result.grounding
        assistant_metadata["citations"] = [
            citation.model_dump(mode="json") for citation in result.citations
        ]
        if result.not_covered:
            assistant_metadata["not_covered"] = result.not_covered
    # A flagged turn already starts with the safety notice ("worth
    # discussing with a qualified healthcare professional"), so the
    # "ask your doctor" note would only repeat it.
    if (
        result.personal_health_question
        and not model_unavailable
        and not schedule_question
        and not mood_question
        and (safety is None or safety.level == SafetyLevel.NONE)
    ):
        assistant_metadata["personal_health_question"] = True
    async with session.begin():
        assistant_record = await conversation_repository.append(
            session=session,
            user_id=user_id,
            conversation_id=request.conversation_id,
            role="assistant",
            content=result.message,
            metadata=assistant_metadata,
        )
        if wants_title and result.conversation_title and not model_unavailable:
            # A turn with no topic yet ("hello") leaves it untitled, and the
            # next turn tries again.
            conversation_title = await conversation_repository.set_title_if_untitled(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
                title=result.conversation_title,
            )
        elif wants_title and conversation_title is None and mood_title(check_in_mood):
            # A mood button with no topic yet ("I'm tired."): the mood names
            # the conversation until a topic replaces it. Needs no model, so
            # it is set even when the model was unavailable.
            conversation_title = await conversation_repository.set_title_if_untitled(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
                title=mood_title(check_in_mood),
            )
        elif (
            wants_title
            and conversation_title is None
            and not request.interaction
            and (safety is None or safety.level == SafetyLevel.NONE)
            and topic_title_from_message(request.message)
        ):
            # The analysis gave no title, but the message is already a short
            # topic ("Physical activities"): it names the conversation, as the
            # user wrote it (conversation/topic_title.py). Needs no model.
            conversation_title = await conversation_repository.set_title_if_untitled(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
                title=topic_title_from_message(request.message),
            )
        if selected_memories and not model_unavailable:
            await memory_repository.record_use(
                session=session,
                user_id=user_id,
                memory_ids=[
                    item["id"] for item in selected_memories
                ],
            )
        if safety is not None and safety.level != SafetyLevel.NONE:
            await safety_event_repository.record(
                user_id=user_id,
                conversation_id=request.conversation_id,
                assessment=safety,
                session=session,
            )

    if safety is not None:
        result.safety_level = safety.level
        result.safety_category = safety.category

    result.conversation_id = request.conversation_id
    result.conversation_title = conversation_title
    result.saved_memories = [
        MemoryCandidateResponse(
            id=memory["id"],
            memory_type=memory["memory_type"],
            value=memory["value"],
            subject=memory["subject"],
        )
        for memory in saved_memories
    ]
    result.user_message = ConversationHistoryMessage.model_validate(
        user_message_record
    )
    result.assistant_message = ConversationHistoryMessage.model_validate(
        assistant_record
    )

    # Background work opens its own sessions on the same database: the
    # request's session is closed once the reply has been sent.
    background_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    may_offer_memory = (
        memory_enabled
        and not activity_handled
        and (safety is None or safety.level == SafetyLevel.NONE)
        and not result.needs_escalation
        and not model_unavailable
        and not user_asked_not_to_remember(request.message)
        # Already handled above, before the reply.
        and not remember_request
        # A reminder (or the time for one) belongs on the Reminders page,
        # not in memories: "Set me a reminder about a meeting on November
        # 20th" was also offered as "Has a meeting on November 20th".
        and not reminder_request
    )
    # The turn analysis already says whether the message states anything
    # lasting; when it says no, the extraction call is skipped. Without an
    # analysis (it failed, or there was no early one) extraction still runs.
    memory_analysis = await _finished_analysis(early_analysis)
    if (
        may_offer_memory
        and interaction is None
        and (memory_analysis is None or memory_analysis.states_lasting_fact)
    ):
        # Runs after the reply is sent; an offer it finds is shown with the
        # next reply (below, as a pending memory). A reply button ("Keep
        # talking") says nothing new, so it is not sent to extraction.
        await _run_after_reply(
            _offer_memory_after_reply(
                sessions=background_sessions,
                user_id=user_id,
                conversation_id=request.conversation_id,
                source_message_id=user_message_record["id"],
                user_message=request.message,
                recent_history=recent_history,
                existing_memories=active_memories,
                caregiver_context=caregiver_context,
            )
        )

    if may_offer_memory:
        async with session.begin():
            pending_memories = await memory_repository.get_pending(
                session=session,
                user_id=user_id,
                limit=1,
                # An offer about the care recipient made before the user
                # stopped being a caregiver is not shown.
                include_care_recipient=caregiver_context is not None,
                conversation_id=request.conversation_id,
            )
        if pending_memories:
            pending = pending_memories[0]
            result.memory_candidates = [
                MemoryCandidateResponse(
                    id=pending["id"],
                    memory_type=pending["memory_type"],
                    # Also labels offers saved before values had to be phrases.
                    value=readable_memory_value(pending["key"], pending["value"]),
                    subject=pending["subject"],
                )
            ]

    async with session.begin():
        total_messages = await conversation_repository.count_messages(
            session=session,
            user_id=user_id,
            conversation_id=request.conversation_id,
        )
        covered_count = (
            summary["covered_message_count"]
            if summary is not None
            else 0
        )
        new_message_count = total_messages - covered_count
        messages_to_summarize = (
            await conversation_repository.get_after(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
                offset=covered_count,
                limit=40,
            )
            if new_message_count >= SUMMARY_INTERVAL and not is_private
            else []
        )
    if messages_to_summarize and not model_unavailable:
        # The summary is only context for later replies, so this one does
        # not wait for it.
        await _run_after_reply(
            _update_summary_after_reply(
                sessions=background_sessions,
                user_id=user_id,
                conversation_id=request.conversation_id,
                previous_summary=(
                    summary["summary"] if summary is not None else None
                ),
                covered_count=covered_count,
                messages=messages_to_summarize,
            )
        )
    timings.mark("total")
    logger.info(
        "Turn timings: %s safety_level=%s streamed=%s",
        timings.summary(),
        safety.level.value if safety is not None else "none",
        "true" if streamed else "false",
    )
    return result


@app.post("/users/me/activities/{activity_id}/action")
async def record_activity_action(
    activity_id: str,
    request: ActivityActionRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    async with session.begin():
        await conversation_repository.ensure_user(
            session=session,
            user_id=user_id,
        )
        conversation = await conversation_repository.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=request.conversation_id,
        )
        if conversation is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "CONVERSATION_NOT_FOUND",
                    "message": "Conversation was not found.",
                },
            )

        activity = await activity_repository.get_approved_by_id(
            session=session,
            activity_id=activity_id,
        )
        if activity is None:
            raise HTTPException(
                status_code=404,
                detail="Activity was not found or is no longer approved.",
            )
        try:
            await activity_repository.record_action(
                session=session,
                user_id=user_id,
                conversation_id=request.conversation_id,
                activity=activity,
                action=request.action.value,
                reason=request.reason,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=409,
                detail=str(exc),
            ) from exc

    return {
        "recorded": True,
        "activity_id": activity_id,
        "action": request.action.value,
    }


@app.get(
    "/users/me/memories",
    response_model=MemoryListResponse,
)
async def list_my_memories(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    async with session.begin():
        await conversation_repository.ensure_user(
            session=session,
            user_id=user_id,
        )
        enabled = await memory_repository.is_enabled(
            session=session,
            user_id=user_id,
        )
        mood_tracking = await memory_repository.is_mood_tracking_enabled(
            session=session,
            user_id=user_id,
        )
        check_in_frequency = await memory_repository.get_check_in_frequency(
            session=session,
            user_id=user_id,
        )
        memories = await memory_repository.get_active(
            session=session,
            user_id=user_id,
            limit=100,
        )
    return MemoryListResponse(
        memory_enabled=enabled,
        mood_tracking_enabled=mood_tracking,
        check_in_frequency=check_in_frequency,
        memories=[
            MemoryCandidateResponse(
                id=item["id"],
                memory_type=item["memory_type"],
                # The user's own words are shown as they typed them.
                value=(
                    item["value"]
                    if item["source_type"] == "user_added"
                    else readable_memory_value(item["key"], item["value"])
                ),
                subject=item["subject"],
            )
            for item in memories
        ],
    )


@app.get(
    "/users/me/memory-settings",
    response_model=MemorySettingsResponse,
)
async def get_memory_settings(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    async with session.begin():
        await conversation_repository.ensure_user(
            session=session,
            user_id=user_id,
        )
        enabled = await memory_repository.is_enabled(
            session=session,
            user_id=user_id,
        )
        mood_tracking = await memory_repository.is_mood_tracking_enabled(
            session=session,
            user_id=user_id,
        )
        check_in_frequency = await memory_repository.get_check_in_frequency(
            session=session,
            user_id=user_id,
        )
    return MemorySettingsResponse(
        memory_enabled=enabled,
        mood_tracking_enabled=mood_tracking,
        check_in_frequency=check_in_frequency,
    )


@app.put(
    "/users/me/memory-settings",
    response_model=MemorySettingsResponse,
)
async def update_memory_settings(
    request: MemorySettingsRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    async with session.begin():
        await conversation_repository.ensure_user(
            session=session,
            user_id=user_id,
        )
        setting = await memory_repository.update_settings(
            session=session,
            user_id=user_id,
            memory_enabled=request.memory_enabled,
            mood_tracking_enabled=request.mood_tracking_enabled,
            check_in_frequency=request.check_in_frequency,
        )
    return MemorySettingsResponse(
        memory_enabled=setting.memory_enabled,
        mood_tracking_enabled=setting.mood_tracking_enabled,
        check_in_frequency=check_in_frequency_of(setting),
    )


@app.post(
    "/users/me/memories",
    response_model=MemoryCandidateResponse,
    status_code=201,
)
async def add_memory(
    request: MemoryAddRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    """A memory the user types in on the Memories page. It is theirs, so it
    is kept as written, but what may never be stored is still refused."""
    value = " ".join(request.value.split())
    if request.subject == MemorySubject.CARE_RECIPIENT:
        profile = await user_profile_repository.get_by_user(user_id)
        if caregiver_profile_context(profile["values"] if profile else None) is None:
            raise HTTPException(
                status_code=422,
                detail="Memories about someone you care for need caregiver mode in your profile.",
            )
    if not added_memory_is_allowed(value, subject=request.subject):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "MEMORY_NOT_ALLOWED",
                "message": (
                    "This can't be kept as a memory. Health details, medicines, "
                    "contact or ID numbers and other people's private details "
                    "are never stored."
                ),
            },
        )
    async with session.begin():
        await conversation_repository.ensure_user(session=session, user_id=user_id)
        if not await memory_repository.is_enabled(session=session, user_id=user_id):
            raise HTTPException(
                status_code=409,
                detail={"code": "MEMORY_OFF", "message": "Turn memory on to add memories."},
            )
        memory = await memory_repository.save_confirmed(
            session=session,
            user_id=user_id,
            # Built as typed: no relabelling, and a key of its own so it
            # never replaces another memory.
            candidate=MemoryCandidate.model_construct(
                memory_type=request.memory_type,
                key=f"added_{uuid4().hex[:12]}",
                value=value,
                confidence=1.0,
                sensitivity=MemorySensitivity.LOW,
                explicitly_stated=True,
                suitable_for_long_term_memory=True,
                expires_in_days=None,
                concise_reason="Added by the user.",
                subject=request.subject,
            ),
            source_type="user_added",
        )
    return MemoryCandidateResponse(
        id=memory["id"],
        memory_type=memory["memory_type"],
        value=memory["value"],
        subject=memory["subject"],
    )


# "Remember from this summary" (frontend: History › Summaries,
# summaries): facts picked out of a saved summary, which the user ticks;
# only the ticked ones become memories. The summary itself is unchanged.
SUMMARY_NOT_FOUND = {"code": "JOURNAL_ENTRY_NOT_FOUND", "message": "That summary was not found."}
MEMORY_OFF = {"code": "MEMORY_OFF", "message": "Turn memory on to keep memories."}


def _memory_key(key: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", key.strip().lower()).strip("_")[:100]
    return cleaned or f"summary_{uuid4().hex[:12]}"


async def _summary_for_memories(session: AsyncSession, user_id: str, entry_id: str) -> JournalEntry:
    entry = await session.get(JournalEntry, entry_id)
    if entry is None or entry.user_id != user_id or not (entry.summary or "").strip():
        raise HTTPException(status_code=404, detail=SUMMARY_NOT_FOUND)
    if not await memory_repository.is_enabled(session=session, user_id=user_id):
        raise HTTPException(status_code=409, detail=MEMORY_OFF)
    return entry


@app.post("/users/me/summaries/{entry_id}/memory-suggestions", response_model=SummaryMemorySuggestions)
async def suggest_memories_from_summary(
    entry_id: str,
    local_today: date | None = None,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> SummaryMemorySuggestions:
    """Facts in a saved summary worth remembering. Nothing is kept here."""
    async with session.begin():
        entry = await _summary_for_memories(session, user_id, entry_id)
        summary, saved_on = entry.summary.strip(), entry.created_at.date()
        existing = await memory_repository.get_active(session=session, user_id=user_id, limit=30)
    profile = await user_profile_repository.get_by_user(user_id)
    caregiver_context = caregiver_profile_context(profile["values"] if profile else None)
    try:
        result = await memory_extractor.extract(
            user_message=summary,
            recent_history=[],
            existing_memories=existing,
            caregiver_context=caregiver_context,
            from_summary={
                "saved_on": saved_on.isoformat(),
                "local_today": (local_today or datetime.now(UTC).date()).isoformat(),
            },
        )
    except AllModelsUnavailableError:
        raise HTTPException(
            status_code=503,
            detail={"code": "SUGGESTIONS_UNAVAILABLE", "message": "I couldn't look through it right now. Please try again."},
        )
    async with session.begin():
        suggestions = await _offerable(session, user_id, result.candidates, caregiver=caregiver_context is not None)
    return SummaryMemorySuggestions(suggestions=suggestions)


async def _offerable(
    session: AsyncSession, user_id: str, candidates: list[MemoryCandidate], *, caregiver: bool, skip_declined: bool = False
) -> list[SummaryMemorySuggestion]:
    """The candidates that may be offered to tick: allowed by the memory
    rules and not already kept (nor, ``skip_declined``, turned down)."""
    suggestions: list[SummaryMemorySuggestion] = []
    for candidate in candidates:
        if candidate.memory_type == MemoryType.REJECTED_SUGGESTION:
            continue
        if not candidate_is_allowed(candidate, caregiver=caregiver):
            continue
        if await memory_repository.has_value(
            session=session,
            user_id=user_id,
            value=candidate.value,
            subject=candidate.subject,
            include_pending=False,
            include_declined=skip_declined,
        ):
            continue
        suggestions.append(
            SummaryMemorySuggestion(
                key=_memory_key(candidate.key),
                memory_type=candidate.memory_type,
                value=candidate.value,
                subject=candidate.subject,
                expires_in_days=(
                    candidate.expires_in_days if candidate.memory_type == MemoryType.TEMPORARY_CONTEXT else None
                ),
            )
        )
    return suggestions


@app.post("/users/me/summaries/{entry_id}/memories")
async def keep_memories_from_summary(
    entry_id: str,
    request: SummaryMemorySave,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    """Keep the suggestions the user ticked. Each is checked again, as a
    memory the user adds by hand; one already kept is skipped."""
    async with session.begin():
        entry = await _summary_for_memories(session, user_id, entry_id)
        conversation_id = entry.conversation_id
    return await _keep_choices(session, user_id, request, source_type="from_summary", conversation_id=conversation_id)


async def _keep_choices(
    session: AsyncSession, user_id: str, request: SummaryMemorySave, *, source_type: str, conversation_id: str | None
) -> dict:
    caregiver = None
    if any(choice.subject == MemorySubject.CARE_RECIPIENT for choice in request.memories):
        profile = await user_profile_repository.get_by_user(user_id)
        caregiver = caregiver_profile_context(profile["values"] if profile else None)
        if caregiver is None:
            raise HTTPException(
                status_code=422,
                detail="Memories about someone you care for need caregiver mode in your profile.",
            )
    for choice in request.memories:
        if not added_memory_is_allowed(" ".join(choice.value.split()), subject=choice.subject):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "MEMORY_NOT_ALLOWED",
                    "message": (
                        "This can't be kept as a memory. Health details, medicines, "
                        "contact or ID numbers and other people's private details "
                        "are never stored."
                    ),
                },
            )
    saved: list[dict] = []
    already: list[str] = []
    async with session.begin():
        if not await memory_repository.is_enabled(session=session, user_id=user_id):
            raise HTTPException(status_code=409, detail=MEMORY_OFF)
        for choice in request.memories:
            value = " ".join(choice.value.split())
            if await memory_repository.has_value(
                session=session, user_id=user_id, value=value, subject=choice.subject, include_pending=False
            ):
                already.append(value)
                continue
            memory = await memory_repository.save_confirmed(
                session=session,
                user_id=user_id,
                candidate=MemoryCandidate.model_construct(
                    memory_type=choice.memory_type,
                    key=choice.key,
                    value=value,
                    confidence=1.0,
                    sensitivity=MemorySensitivity.LOW,
                    explicitly_stated=True,
                    suitable_for_long_term_memory=True,
                    expires_in_days=choice.expires_in_days,
                    concise_reason="Ticked by the user from a list of suggestions.",
                    subject=choice.subject,
                ),
                source_type=source_type,
                conversation_id=conversation_id,
            )
            saved.append({"id": memory["id"], "value": memory["value"], "subject": memory["subject"]})
    return {"saved": saved, "already": already}


# "Remember something from today", offered after Pause here: the user's
# messages since the last offer in this conversation (memory_review_through),
# so coming back to it later offers only what is new.
CONVERSATION_NOT_FOUND = {"code": "CONVERSATION_NOT_FOUND", "message": "Conversation was not found."}
NOT_FOR_THIS_CONVERSATION = {
    "code": "MEMORY_NOT_USED_HERE",
    "message": "Nothing from private conversations or reflections is remembered.",
}


async def _conversation_for_memories(session: AsyncSession, user_id: str, conversation_id: str):
    conversation = await conversation_repository.get_owned(
        session=session, user_id=user_id, conversation_id=conversation_id
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND)
    if not conversation.allow_memory_extraction:
        raise HTTPException(status_code=409, detail=NOT_FOR_THIS_CONVERSATION)
    if not await memory_repository.is_enabled(session=session, user_id=user_id):
        raise HTTPException(status_code=409, detail=MEMORY_OFF)
    return conversation


@app.post("/conversations/{conversation_id}/memory-suggestions", response_model=SummaryMemorySuggestions)
async def suggest_memories_from_today(
    conversation_id: str,
    local_today: date | None = None,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> SummaryMemorySuggestions:
    """Facts worth remembering in what the user wrote since the last offer.
    Nothing is kept; what was looked at is not offered again."""
    async with session.begin():
        conversation = await _conversation_for_memories(session, user_id, conversation_id)
        query = select(Message).where(
            Message.conversation_id == conversation.id, Message.user_id == user_id, Message.role == "user"
        )
        if conversation.memory_review_through is not None:
            query = query.where(Message.created_at > conversation.memory_review_through)
        rows = (await session.scalars(query.order_by(Message.created_at))).all()
        # Reply-control presses ("Pause here") are not the user's words.
        written = [m for m in rows if not (m.message_metadata or {}).get("interaction")]
        through = rows[-1].created_at if rows else None
        existing = await memory_repository.get_active(session=session, user_id=user_id, limit=30)
    if not written:
        if through is not None:
            async with session.begin():
                conversation = await _conversation_for_memories(session, user_id, conversation_id)
                conversation.memory_review_through = through
        return SummaryMemorySuggestions(suggestions=[], nothing_new=True)
    profile = await user_profile_repository.get_by_user(user_id)
    caregiver_context = caregiver_profile_context(profile["values"] if profile else None)
    try:
        result = await memory_extractor.extract(
            user_message="\n".join(m.content for m in written[-40:])[:8000],
            recent_history=[],
            existing_memories=existing,
            caregiver_context=caregiver_context,
            from_today={"local_today": (local_today or datetime.now(UTC).date()).isoformat()},
        )
    except AllModelsUnavailableError:
        raise HTTPException(
            status_code=503,
            detail={"code": "SUGGESTIONS_UNAVAILABLE", "message": "I couldn't look through it right now. Please try again."},
        )
    async with session.begin():
        conversation = await _conversation_for_memories(session, user_id, conversation_id)
        suggestions = await _offerable(
            session, user_id, result.candidates, caregiver=caregiver_context is not None, skip_declined=True
        )
        # Looked at, whether or not anything is ticked: not offered again.
        conversation.memory_review_through = through
    return SummaryMemorySuggestions(suggestions=suggestions)


@app.post("/conversations/{conversation_id}/memories")
async def keep_memories_from_today(
    conversation_id: str,
    request: SummaryMemorySave,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    """Keep what the user ticked from today's suggestions."""
    async with session.begin():
        conversation = await _conversation_for_memories(session, user_id, conversation_id)
        conversation_key = conversation.id
    return await _keep_choices(
        session, user_id, request, source_type="end_of_conversation", conversation_id=conversation_key
    )


@app.post("/users/me/memories/{memory_id}/decision")
async def decide_memory(
    memory_id: UUID,
    request: MemoryDecisionRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    async with session.begin():
        await conversation_repository.ensure_user(
            session=session,
            user_id=user_id,
        )
        memory = await memory_repository.decide(
            session=session,
            user_id=user_id,
            memory_id=memory_id,
            confirm=request.decision == MemoryDecision.CONFIRM,
        )
    if memory is None:
        raise HTTPException(status_code=404, detail="Memory was not found.")
    return {"status": memory["status"], "memory": memory}


@app.patch("/users/me/memories/{memory_id}")
async def update_memory(
    memory_id: UUID,
    request: MemoryUpdateRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    if not memory_value_is_allowed("user_correction", request.value):
        raise HTTPException(
            status_code=422,
            detail="Memory text contains information that cannot be saved.",
        )
    try:
        async with session.begin():
            memory = await memory_repository.update_value(
                session=session,
                user_id=user_id,
                memory_id=memory_id,
                value=request.value,
            )
    except MemoryValueNotAllowed:
        raise HTTPException(
            status_code=422,
            detail="Memory text contains information that cannot be saved.",
        )
    if memory is None:
        raise HTTPException(status_code=404, detail="Memory was not found.")
    return {"memory": memory}


@app.delete("/users/me/memories")
async def delete_all_memories(
    subject: MemorySubject | None = None,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    """Delete all memories, or with ``?subject=care_recipient`` only those
    about the person the user cares for (offered when they stop being a
    caregiver)."""
    async with session.begin():
        deleted_count = await memory_repository.delete_all(
            session=session,
            user_id=user_id,
            subject=subject,
        )
    return {"deleted_count": deleted_count}


@app.delete("/users/me/memories/{memory_id}")
async def delete_memory(
    memory_id: UUID,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
):
    async with session.begin():
        deleted = await memory_repository.delete(
            session=session,
            user_id=user_id,
            memory_id=memory_id,
        )
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory was not found.")
    return {"deleted": True}
