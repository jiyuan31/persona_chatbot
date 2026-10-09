"""Request and response contracts used by the FastAPI chat endpoints."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatHistoryMessage(BaseModel):
    role: Literal["user", "model"]
    text: str = Field(min_length=1, max_length=10_000)


class ProfileUpdateRequest(BaseModel):
    values: dict[str, Any]


class ProfileResponse(BaseModel):
    id: str
    version: int
    values: dict[str, Any]
    onboarding_completed: bool


class PersonaUpdateRequest(BaseModel):
    values: dict[str, Any]


class PersonaResponse(BaseModel):
    id: str
    version: int
    values: dict[str, Any]
    onboarding_completed: bool


class ChatRequest(BaseModel):
    conversation_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=10_000)
    recent_history: list[ChatHistoryMessage] = Field(
        default_factory=list,
        max_length=20,
    )


class ChatResponse(BaseModel):
    message: str
    gmmar_stage: str
    needs_escalation: bool = False