from typing import Any

from pydantic import BaseModel, Field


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


class ChatResponse(BaseModel):
    message: str
    gmmar_stage: str
    needs_escalation: bool = False