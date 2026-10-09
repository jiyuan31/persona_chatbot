"""Pydantic models for avatar selection and user-facing avatar responses."""

from typing import Any, Literal

from pydantic import BaseModel, Field


AvatarSource = Literal[
    "none",
    "catalog",
    "generated",
    "uploaded",
]


class AvatarSelectionRequest(BaseModel):
    catalog_avatar_id: str | None = None


class UserAvatarResponse(BaseModel):
    id: str
    source: AvatarSource
    version: int

    portrait_url: str | None = None
    thumbnail_url: str | None = None
    alt_text: str | None = None

    configuration: dict[str, Any] = Field(
        default_factory=dict
    )