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
