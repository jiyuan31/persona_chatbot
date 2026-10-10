from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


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


class MemoryStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
    DELETED = "deleted"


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
