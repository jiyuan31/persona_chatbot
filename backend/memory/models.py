import re
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class CheckInFrequency(str, Enum):
    """How often the app itself asks how the user is.

    It paces the daily mood question and, for caregivers, the "How are you
    holding up?" check-in; it never stops support offered after repeated
    strain, which answers what the user said. Users decide how often they
    are asked (CareMirror, Shi et al. 2026, §3.2, §6.1.2, §7.3.1).
    """

    DAILY = "daily"
    FEW_TIMES_A_WEEK = "few_times_a_week"
    # Never on the app's own initiative; the user can still say how they feel.
    ON_REQUEST = "on_request"


class MemoryType(str, Enum):
    STABLE_PREFERENCE = "stable_preference"
    ROUTINE = "routine"
    INTEREST = "interest"
    GOAL = "goal"
    ACCESSIBILITY_NEED = "accessibility_need"
    AVOIDED_TOPIC = "avoided_topic"
    REJECTED_SUGGESTION = "rejected_suggestion"
    TEMPORARY_CONTEXT = "temporary_context"


class MemorySensitivity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class MemorySubject(str, Enum):
    """Who a memory is about. Only caregivers get care-recipient memories."""
    SELF = "self"
    CARE_RECIPIENT = "care_recipient"


class MemoryStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
    DELETED = "deleted"


_KEY_PREFIXES = ("user_", "users_", "my_")
# "The user is 72" -> "Is 72"; "The user's favourite..." -> "Favourite...".
_ABOUT_THE_USER = re.compile(r"^(?:the\s+)?user(?:'s|’s)?\s+(?=\S)", re.IGNORECASE)
_CJK = re.compile(r"[㐀-鿿豈-﫿]")


def readable_memory_value(key: str, value: str) -> str:
    """The value as the user will read it in "Remember this?".

    The value is shown on its own, so a bare answer such as "60" (key
    "user_age") means nothing. Such values get a label made from the key:
    "Age: 60". Values that are already a phrase are left as they are,
    except that a leading "The user" is dropped: the user reads it about
    themselves.
    """
    value = " ".join(value.split())
    stripped = _ABOUT_THE_USER.sub("", value, count=1)
    if stripped != value:
        value = stripped[:1].upper() + stripped[1:]
    # A phrase has at least two words with letters ("Is 60 years old");
    # "60", "vegetarian" or "30 min" need the label. Chinese has no spaces,
    # so there a phrase is at least four characters ("每天早上打太极").
    if sum(1 for word in value.split() if re.search(r"[^\W\d_]", word)) >= 2:
        return value
    if len(_CJK.findall(value)) >= 4:
        return value
    label = key.strip().lower()
    for prefix in _KEY_PREFIXES:
        if label.startswith(prefix):
            label = label[len(prefix):]
            break
    label = " ".join(re.split(r"[_\W]+", label)).strip()
    if not label:
        return value
    return f"{label[0].upper()}{label[1:]}: {value}"


class MemoryCandidate(BaseModel):
    memory_type: MemoryType
    key: str = Field(min_length=1, max_length=100)
    value: str = Field(min_length=1, max_length=500)
    confidence: float = Field(ge=0.0, le=1.0)
    sensitivity: MemorySensitivity
    explicitly_stated: bool = False
    suitable_for_long_term_memory: bool = False
    expires_in_days: int | None = Field(default=None, ge=1, le=365)
    concise_reason: str = Field(default="", max_length=200)
    subject: MemorySubject = MemorySubject.SELF

    @model_validator(mode="after")
    def _readable_value(self) -> "MemoryCandidate":
        self.value = readable_memory_value(self.key, self.value)[:500]
        return self


class MemoryExtractionResult(BaseModel):
    candidates: list[MemoryCandidate] = Field(
        default_factory=list,
        max_length=5,
    )


class MemoryDecision(str, Enum):
    CONFIRM = "confirm"
    REJECT = "reject"


class MemoryDecisionRequest(BaseModel):
    decision: MemoryDecision


class MemoryUpdateRequest(BaseModel):
    value: str = Field(min_length=1, max_length=500)


# What a user can add by hand. Temporary context needs an expiry and a
# rejected suggestion comes from a conversation, so neither is offered.
ADDABLE_MEMORY_TYPES = (
    MemoryType.STABLE_PREFERENCE,
    MemoryType.ROUTINE,
    MemoryType.INTEREST,
    MemoryType.GOAL,
    MemoryType.ACCESSIBILITY_NEED,
    MemoryType.AVOIDED_TOPIC,
)


class SummaryMemorySuggestion(BaseModel):
    """A fact picked out of a saved summary, or of today's part of a
    conversation, for the user to tick or not."""

    key: str
    memory_type: MemoryType
    value: str
    subject: MemorySubject = MemorySubject.SELF
    # Plans only: kept this many days from today, then dropped.
    expires_in_days: int | None = None


class SummaryMemorySuggestions(BaseModel):
    suggestions: list[SummaryMemorySuggestion]
    # Today's part of a conversation only: nothing new was written since the
    # last offer, so nothing was looked at.
    nothing_new: bool = False


class SummaryMemoryChoice(BaseModel):
    """One ticked suggestion, sent back to be kept. Checked again on the
    server as a memory the user adds by hand: it is their choice."""

    key: str = Field(pattern=r"^[a-z0-9_]{1,100}$")
    memory_type: MemoryType
    value: str = Field(min_length=1, max_length=200)
    subject: MemorySubject = MemorySubject.SELF
    expires_in_days: int | None = Field(default=None, ge=1, le=365)

    @model_validator(mode="after")
    def _keepable(self) -> "SummaryMemoryChoice":
        if self.memory_type == MemoryType.REJECTED_SUGGESTION:
            raise ValueError("This kind of memory cannot be kept from a summary.")
        if self.memory_type == MemoryType.TEMPORARY_CONTEXT:
            if self.expires_in_days is None:
                raise ValueError("A plan needs an end date.")
        else:
            self.expires_in_days = None
        return self


class SummaryMemorySave(BaseModel):
    memories: list[SummaryMemoryChoice] = Field(min_length=1, max_length=5)


class MemoryAddRequest(BaseModel):
    value: str = Field(min_length=1, max_length=200)
    memory_type: MemoryType = MemoryType.STABLE_PREFERENCE
    subject: MemorySubject = MemorySubject.SELF

    @model_validator(mode="after")
    def _addable(self) -> "MemoryAddRequest":
        if not self.value.strip():
            raise ValueError("Please write what to remember.")
        if self.memory_type not in ADDABLE_MEMORY_TYPES:
            raise ValueError("This kind of memory cannot be added by hand.")
        if (
            self.subject == MemorySubject.CARE_RECIPIENT
            and self.memory_type in (MemoryType.GOAL,)
        ):
            raise ValueError("A goal is yours, not the person you care for.")
        return self


class MemorySettingsRequest(BaseModel):
    # Omitted settings are left unchanged.
    memory_enabled: bool | None = None
    mood_tracking_enabled: bool | None = None
    check_in_frequency: CheckInFrequency | None = None


class ConversationSummaryResult(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)


class MemoryCandidateResponse(BaseModel):
    id: str
    memory_type: MemoryType
    value: str
    subject: MemorySubject = MemorySubject.SELF


class MemoryListResponse(BaseModel):
    memory_enabled: bool
    mood_tracking_enabled: bool = True
    check_in_frequency: CheckInFrequency = CheckInFrequency.DAILY
    memories: list[MemoryCandidateResponse]


class MemorySettingsResponse(BaseModel):
    memory_enabled: bool
    mood_tracking_enabled: bool = True
    check_in_frequency: CheckInFrequency = CheckInFrequency.DAILY


class StoredConversationSummary(BaseModel):
    summary: str
    covered_message_count: int
    last_message_id: str | None = None
    updated_at: datetime
