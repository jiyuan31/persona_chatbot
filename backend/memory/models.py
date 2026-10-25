import re
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, model_validator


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


def readable_memory_value(key: str, value: str) -> str:
    """The value as the user will read it in "Remember this?".

    The value is shown on its own, so a bare answer such as "60" (key
    "user_age") means nothing. Such values get a label made from the key:
    "Age: 60". Values that are already a phrase are left as they are.
    """
    value = " ".join(value.split())
    # A phrase has at least two words with letters ("Is 60 years old");
    # "60", "vegetarian" or "30 min" need the label.
    if sum(1 for word in value.split() if re.search(r"[^\W\d_]", word)) >= 2:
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


class MemorySettingsRequest(BaseModel):
    memory_enabled: bool


class ConversationSummaryResult(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)


class MemoryCandidateResponse(BaseModel):
    id: str
    memory_type: MemoryType
    value: str
    subject: MemorySubject = MemorySubject.SELF


class MemoryListResponse(BaseModel):
    memory_enabled: bool
    memories: list[MemoryCandidateResponse]


class MemorySettingsResponse(BaseModel):
    memory_enabled: bool


class StoredConversationSummary(BaseModel):
    summary: str
    covered_message_count: int
    last_message_id: str | None = None
    updated_at: datetime
