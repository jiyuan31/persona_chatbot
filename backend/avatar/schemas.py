from typing import Any, Literal

from pydantic import BaseModel, Field


AvatarSource = Literal[
    "none",
    "catalog",
    "generated",
    "uploaded",
]


class AvatarSelectionRequest(BaseModel):
    """Payload sent when a user chooses or clears an avatar selection."""
    catalog_avatar_id: str | None = None


class UserAvatarResponse(BaseModel):
    """Public response returned after saving or retrieving an avatar choice."""
    id: str
    source: AvatarSource
    version: int

    portrait_url: str | None = None
    thumbnail_url: str | None = None
    alt_text: str | None = None
    # Catalog pictures only: the read-aloud voice follows it.
    presentation: Literal["female", "male"] | None = None

    configuration: dict[str, Any] = Field(
        default_factory=dict
    )