from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# Why a reply was not helpful; the labels are repeated in
# frontend-next/lib/feedback.ts. Each one lines up with a part of the
# assistant that can be measured on its own (see backend/feedback/report.py).
FEEDBACK_REASONS: dict[str, str] = {
    "not_helpful": "Not helpful",
    "repeated": "Repeated itself",  # gmmar/repetition.py
    "too_long": "Too long",  # persona response_length
    "unwanted_advice": "Advice I didn't ask for",  # ask_before_advice, GMMAR Ask
    "misunderstood": "Didn't understand me",
    "health_info_wrong": "Health info seemed wrong",  # approved knowledge sources
    "other": "Something else",
}

MAXIMUM_COMMENT_LENGTH = 500

FeedbackReason = Literal[
    "not_helpful",
    "repeated",
    "too_long",
    "unwanted_advice",
    "misunderstood",
    "health_info_wrong",
    "other",
]


class FeedbackRequest(BaseModel):
    rating: Literal[1, -1]
    reasons: list[FeedbackReason] = Field(default_factory=list, max_length=len(FEEDBACK_REASONS))
    comment: str | None = Field(default=None, max_length=MAXIMUM_COMMENT_LENGTH)

    @field_validator("reasons")
    @classmethod
    def _unique(cls, reasons: list[str]) -> list[str]:
        return list(dict.fromkeys(reasons))

    @field_validator("comment")
    @classmethod
    def _strip(cls, comment: str | None) -> str | None:
        return " ".join(comment.split()) or None if comment else None


class MessageFeedbackOut(BaseModel):
    """What the reply's buttons show; returned with each message."""

    rating: Literal[1, -1]
    reasons: list[str] = Field(default_factory=list)
    comment: str | None = None
    updated_at: datetime | None = None


# Problems and suggestions about the app itself (Send feedback page). The
# labels are repeated in frontend-next/lib/feedback.ts.
APP_FEEDBACK_KINDS: dict[str, str] = {
    "problem": "Something went wrong",
    "suggestion": "An idea or suggestion",
}

APP_FEEDBACK_AREAS: dict[str, str] = {
    "conversations": "Conversations",
    "memories": "Memories",
    "reminders": "Reminders",
    "games": "Games",
    "groups": "Find a group",
    "summaries": "Summaries",
    "settings": "About you and Settings",
    "text_and_voice": "Text and voice",
    "account": "Account and signing in",
    "other": "Something else",
}

MAXIMUM_APP_FEEDBACK_LENGTH = 2000
# Pictures per report, and bytes per picture after the browser has shrunk it
# (frontend-next/lib/images.ts keeps screenshots well under this).
MAXIMUM_APP_FEEDBACK_IMAGES = 3
MAXIMUM_APP_FEEDBACK_IMAGE_BYTES = 3 * 1024 * 1024

IMAGE_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
}


def image_type(data: bytes) -> str | None:
    """PNG or JPEG by the file's own first bytes (the declared type is not trusted)."""
    return next((kind for signature, kind in IMAGE_SIGNATURES.items() if data.startswith(signature)), None)

AppFeedbackKind = Literal["problem", "suggestion"]
AppFeedbackArea = Literal[
    "conversations",
    "memories",
    "reminders",
    "games",
    "groups",
    "summaries",
    "settings",
    "text_and_voice",
    "account",
    "other",
]


class AppFeedbackCreate(BaseModel):
    kind: AppFeedbackKind
    area: AppFeedbackArea | None = None
    message: str = Field(min_length=1, max_length=MAXIMUM_APP_FEEDBACK_LENGTH)

    @field_validator("message")
    @classmethod
    def _strip(cls, message: str) -> str:
        # Line breaks are kept (steps to reproduce a problem); blank lines are not.
        lines = [" ".join(line.split()) for line in message.splitlines()]
        text = "\n".join(line for line in lines if line)
        if not text:
            raise ValueError("Please write a few words.")
        return text


class AppFeedbackImageOut(BaseModel):
    """Read with GET /users/me/feedback/images/{id}."""

    id: str


class AppFeedbackOut(BaseModel):
    id: str
    kind: AppFeedbackKind
    area: AppFeedbackArea | None = None
    message: str
    images: list[AppFeedbackImageOut] = Field(default_factory=list)
    created_at: datetime


class AppFeedbackList(BaseModel):
    items: list[AppFeedbackOut]
