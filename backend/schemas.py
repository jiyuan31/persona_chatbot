from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from .gmmar.models import GMMARStage
from .activity.models import ActivityCard
from .feedback.schemas import MessageFeedbackOut
from .knowledge.models import KnowledgeCitation
from .memory.models import MemoryCandidateResponse
from .safety.models import SafetyCategory, SafetyLevel


class ChatHistoryMessage(BaseModel):
    """A single message in the conversation transcript."""
    role: Literal["user", "model"]
    text: str = Field(min_length=1, max_length=10_000)


class ProfileUpdateRequest(BaseModel):
    """Payload used to update user profile values for the current user."""
    values: dict[str, Any]
    # The user confirmed a country and city that seem to disagree
    # (see user_profile/places.py); without it such a save is answered 409.
    confirm_place: bool = False


class ProfileResponse(BaseModel):
    """Response returned after a profile record is read or saved."""
    id: str
    version: int
    values: dict[str, Any]
    onboarding_completed: bool
    # After a save: the city with a near-miss place name corrected ("Did you
    # mean Bethlehem?"), for the user to accept or not. Never applied here.
    city_suggestion: str | None = None


class PersonaUpdateRequest(BaseModel):
    """Payload used to update persona values for the current user."""
    values: dict[str, Any]


class PersonaResponse(BaseModel):
    """Response returned after a persona record is read or saved."""
    id: str
    version: int
    values: dict[str, Any]
    onboarding_completed: bool


class ChatRequest(BaseModel):
    """Incoming chat request containing the next user message and recent history."""
    conversation_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=10_000)
    recent_history: list[ChatHistoryMessage] = Field(
        default_factory=list,
        max_length=20,
    )
    # Set when the user pressed a reply control instead of typing
    # (see backend/gmmar/initiative.py). The message holds its label.
    interaction: Literal["keep_talking", "suggestions", "pause"] | None = None
    # Set when the user answered a caregiver check-in with a mood button
    # ("Doing okay", "Tired", "Struggling"). The message holds the sentence
    # the button sends; this is the mood the user chose themself
    # (gmmar/caregiving.py, CHECK_IN_MOODS).
    check_in_mood: Literal["okay", "tired", "struggling"] | None = None
    # Where the mood button was: under a caregiver check-in question (counts
    # as caregiver strain; caregivers only) or under the "How are you doing
    # today?" greeting (the user's own day, low mood only; anyone), or on
    # the daily check-in card asking the same: "welcome_back" in an older
    # conversation, "new_conversation" under a greeting that asked something
    # else (like "greeting", with the card's question put before it for the
    # reply; conversation/greeting.py, check_in_card_question).
    mood_source: Literal["check_in", "greeting", "welcome_back", "new_conversation"] = "check_in"
    # Set when the user edited their last message: that message and its
    # reply are replaced by this one (only the latest user message).
    replaces_message_id: str | None = Field(default=None, min_length=1, max_length=64)
    # The browser's IANA time zone, for "Remind me ... at 8" (backend/reminders).
    timezone: str | None = Field(default=None, max_length=64)


class ConversationStartRequest(BaseModel):
    """Request body used to mark a conversation as started."""
    conversation_id: str = Field(min_length=1)


class ConversationSummary(BaseModel):
    id: str
    # None until the user renames the conversation; the interface shows a
    # neutral label instead. Titles are never made from message text.
    title: str | None
    # Always None: message text is not shown in conversation lists, which
    # anyone near the screen can see. Kept so older clients still parse.
    preview: str | None = None
    updated_at: datetime
    message_count: int
    # Additive fields (the Chainlit client ignores them).
    status: Literal["active", "completed", "archived"] = "active"
    created_at: datetime | None = None
    last_message_at: datetime | None = None
    privacy_mode: Literal["saved", "ephemeral"] = "saved"
    # Private sessions only: when the conversation will be permanently deleted.
    expires_at: datetime | None = None
    session_type: Literal["talk", "journal", "information", "plan"] = "talk"
    # "care": started with "Help caring for someone" (caregiver mode).
    focus: Literal["self", "care"] = "self"
    # The saved Journal summary the user chose to use as context, if any.
    context_entry: "ContextEntry | None" = None
    # The album photo it was started from ("Talk about this photo"), if any.
    context_photo: "ContextEntry | None" = None


class ContextEntry(BaseModel):
    id: str
    title: str | None


class ConversationHistoryResponse(BaseModel):
    conversations: list[ConversationSummary]
    next_offset: int | None = None


class ConversationHistoryMessage(BaseModel):
    id: str
    role: Literal["user", "assistant", "system"]
    content: str
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)
    # The user's thumbs up/down on an assistant reply (backend/feedback).
    feedback: MessageFeedbackOut | None = None


class ConversationDetailResponse(ConversationSummary):
    messages: list[ConversationHistoryMessage]
    has_older_messages: bool


class ConversationMessagesPage(BaseModel):
    messages: list[ConversationHistoryMessage]
    has_older_messages: bool


class GreetingOptions(BaseModel):
    """Inputs for the opening greeting (backend/conversation/greeting.py)."""
    # The client's local hour, for "Good morning"; None gives "Hello".
    local_hour: int | None = Field(default=None, ge=0, le=23)
    # Which wording to use; wraps around the available templates.
    variant: int = Field(default=0, ge=0, le=1000)
    # Ask how the user is ("How are you doing today?"), with mood buttons
    # under it; the client asks at most once a day (greeting.py). Ignored in
    # private sessions and while *Mood tracking* is off.
    ask_mood: bool = False
    # "Or talk freely about…": the greeting asks about this topic instead
    # (conversation/greeting.py TOPICS), for a Talk freely conversation.
    topic: Literal[
        "family_friends",
        "looking_back",
        "hobbies",
        "feeling_lonely",
        "missing_someone",
        "worries",
        "aches_pains",
    ] | None = None


class ConversationCreateRequest(BaseModel):
    id: UUID | None = None  # legacy Chainlit only; the Next.js app omits it
    title: str | None = Field(default=None, min_length=1, max_length=200)
    privacy_mode: Literal["saved", "ephemeral"] = "saved"
    session_type: Literal["talk", "journal", "information", "plan"] = "talk"
    # "care": the user is a caregiver and wants help caring for someone.
    focus: Literal["self", "care"] = "self"
    # When set, the assistant's greeting is saved as the first message.
    greeting: GreetingOptions | None = None
    # A saved Journal summary to use as context (the user's choice).
    context_entry_id: str | None = Field(default=None, min_length=1, max_length=36)
    # An album photo to talk about ("Talk about this photo"): its title, date
    # and story are context, and the greeting asks about it.
    context_photo_id: str | None = Field(default=None, min_length=1, max_length=36)


class GreetingPreview(BaseModel):
    message: str
    # The greeting asks how the user is, so mood buttons are shown under it.
    asks_mood: bool = False


class ConversationCreatedResponse(ConversationSummary):
    # The saved greeting, so the client can show it without refetching.
    greeting_message: ConversationHistoryMessage | None = None


class ConversationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["active", "archived"] | None = None
    # Stop using the saved Journal summary as context.
    clear_context: bool = False

    @model_validator(mode="after")
    def require_change(self):
        if self.title is None and self.status is None and not self.clear_context:
            raise ValueError("Provide a title, a status or clear_context.")
        if self.title is not None and not self.title.strip():
            raise ValueError("Please enter a title.")
        return self


class ChatResponse(BaseModel):
    """Structured response returned after a chat turn is processed."""
    message: str
    gmmar_stage: GMMARStage | None = None
    needs_escalation: bool = False
    safety_level: SafetyLevel = SafetyLevel.NONE
    safety_category: SafetyCategory = SafetyCategory.NONE
    suggestions: list[dict[str, Any]] = Field(default_factory=list)
    activity: ActivityCard | None = None
    memory_candidates: list[MemoryCandidateResponse] = Field(
        default_factory=list
    )
    # Saved this turn because the user asked ("Can you remember that...?");
    # shown with an Undo, not as an offer.
    saved_memories: list[MemoryCandidateResponse] = Field(
        default_factory=list
    )
    # Approved sources the reply relied on, resolved server-side from the
    # source ids the model cited; never taken from model output directly.
    citations: list[KnowledgeCitation] = Field(default_factory=list)
    # How well the reply is backed by approved sources ("none", "sourced",
    # "partial", "unsourced"; see knowledge/grounding.py), what the cited
    # sources do not cover, and whether the user asked about their own
    # medicines or conditions. Stored in the assistant message metadata.
    grounding: str = "none"
    not_covered: str | None = None
    personal_health_question: bool = False
    # Journaling limits the first draft broke and that were then corrected
    # (also stored in the assistant message metadata for evaluation).
    journal_adjustments: list[str] = Field(default_factory=list)
    # What the first draft repeated from recent replies and whether the one
    # retry fixed it (also stored in the message metadata for evaluation).
    # None when the check did not run (pause, safety and game replies).
    repetition_adjustments: list[str] | None = None
    # Whether a follow-up question was allowed this turn and why
    # ("allowed", "blocked:venting", "blocked:pause", ...), for evaluation.
    question_policy: str | None = None
    # Who the turn was about ("self", "care_recipient", "both", "unclear");
    # see TurnAnalysis.subject. Stored in the message metadata.
    subject: str | None = None
    # Whether the reply checked on the caregiver themself ("question" or
    # "statement"; see gmmar/caregiving.py). Stored in the message metadata.
    caregiver_check_in: str | None = None
    # The user's mood this turn ("worried", "tired", ...), and caregiver
    # strain (gmmar/caregiving.py, phase 6). Stored in the message metadata.
    affect: str | None = None
    caregiver_strain: bool = False
    support_nudge: str | None = None
    # "caregiver" or "wellbeing" (low mood, any user) when support was raised.
    support_kind: str | None = None
    # How support was raised ("offer" asks first, "inline" suggests), and
    # whether the user said yes to an earlier offer (gmmar/caregiving.py).
    support_form: str | None = None
    support_accepted: bool = False
    # "asked" or "lonely" when a "Find a group" card is shown under the
    # reply (backend/community/offer.py). Stored in the message metadata.
    group_offer: str | None = None
    # A reminder the user asked for, waiting for them to confirm it
    # (backend/reminders/policy.py). Stored in the message metadata.
    reminder_proposal: dict[str, Any] | None = None
    # The turn analysis failed and a neutral default was used (see
    # GMMAROrchestrator.respond). Stored in the message metadata.
    analysis_unavailable: bool = False
    # The model that wrote the reply and the settings it was written with
    # (services/chatbot.py reply_settings), stored in the message metadata
    # for rating breakdowns. Never sent to the browser.
    answered_by: str | None = Field(default=None, exclude=True)
    reply_settings: dict[str, Any] | None = Field(default=None, exclude=True)
    # Additive fields so the client does not need to refetch the conversation.
    conversation_id: str | None = None
    conversation_title: str | None = None
    user_message: ConversationHistoryMessage | None = None
    assistant_message: ConversationHistoryMessage | None = None