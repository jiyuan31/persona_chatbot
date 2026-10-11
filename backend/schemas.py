from typing import Any, Literal

from pydantic import BaseModel, Field

from .gmmar.models import GMMARStage
from .activity.models import ActivityCard
from .memory.models import MemoryCandidateResponse
from .safety.models import SafetyCategory, SafetyLevel


class ChatHistoryMessage(BaseModel):
    """A single message in the conversation transcript."""
    role: Literal["user", "model"]
    text: str = Field(min_length=1, max_length=10_000)


class ProfileUpdateRequest(BaseModel):
    """Payload used to update user profile values for the current user."""
    values: dict[str, Any]


class ProfileResponse(BaseModel):
    """Response returned after a profile record is read or saved."""
    id: str
    version: int
    values: dict[str, Any]
    onboarding_completed: bool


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


class ConversationStartRequest(BaseModel):
    """Request body used to mark a conversation as started."""
    conversation_id: str = Field(min_length=1)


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