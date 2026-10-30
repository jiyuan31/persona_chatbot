from enum import Enum
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator


class ReadinessStatus(str, Enum):
    ELIGIBLE = "eligible"
    NEEDS_INFORMATION = "needs_information"
    NOT_ELIGIBLE = "not_eligible"
    PROFESSIONAL_REVIEW = "professional_review"


class ActivityAction(str, Enum):
    ACCEPTED = "accepted"
    LATER = "later"
    DECLINED = "declined"
    STARTED = "started"
    COMPLETED = "completed"
    STOPPED = "stopped"


class ActivityReadiness(BaseModel):
    can_walk_independently: bool | None = None
    uses_mobility_aid: bool | None = None
    current_dizziness: bool | None = None
    current_chest_discomfort: bool | None = None
    unusual_shortness_of_breath: bool | None = None
    recent_fall: bool | None = None
    recent_surgery: bool | None = None
    current_new_or_worsening_pain: bool | None = None
    clinician_activity_restriction: bool | None = None


class ActivityMediaInput(BaseModel):
    media_type: Literal["image", "video", "animation"]
    media_url: str = Field(min_length=1, max_length=1000)
    thumbnail_url: str | None = Field(default=None, max_length=1000)
    alt_text: str = Field(min_length=1, max_length=1000)
    caption: str | None = Field(default=None, max_length=1000)
    review_status: Literal["draft", "approved", "retired"] = "draft"
    reviewer: str | None = Field(default=None, max_length=255)
    reviewed_at: str | None = None
    review_due_at: str | None = None
    display_order: int = Field(default=0, ge=0)

    @field_validator("media_url", "thumbnail_url")
    @classmethod
    def local_media_only(cls, value: str | None) -> str | None:
        if value is None:
            return value
        parsed = urlparse(value)
        if parsed.scheme or parsed.netloc or not parsed.path.startswith(
            "/media/activities/"
        ):
            raise ValueError("Activity media must use a local /media/activities/ path.")
        if ".." in parsed.path.split("/"):
            raise ValueError("Activity media path cannot traverse directories.")
        return value

    @model_validator(mode="after")
    def approved_media_has_review(self):
        if self.review_status == "approved" and not (
            self.reviewer and self.reviewed_at
        ):
            raise ValueError(
                "Approved activity media requires reviewer and reviewed_at."
            )
        return self


class ActivityCatalogInput(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    category: str = Field(min_length=1, max_length=100)
    locale: str = Field(default="en-US", max_length=20)
    status: Literal["draft", "under_review", "approved", "retired"] = "draft"
    summary: str = Field(min_length=1, max_length=2000)
    duration_text: str | None = Field(default=None, max_length=100)
    intensity: Literal["very_light", "light", "moderate"] = "light"
    instructions: list[str] = Field(default_factory=list, max_length=5)
    precautions: list[str] = Field(default_factory=list, max_length=10)
    stop_conditions: list[str] = Field(default_factory=list, max_length=10)
    eligibility_rules: dict[str, Any] = Field(default_factory=dict)
    reviewer: str | None = Field(default=None, max_length=255)
    reviewed_at: str | None = None
    review_due_at: str | None = None
    version: int = Field(default=1, ge=1)
    media: list[ActivityMediaInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def approved_activity_has_reviewed_media(self):
        if self.status == "approved":
            if not (self.reviewer and self.reviewed_at):
                raise ValueError(
                    "Approved activities require reviewer and reviewed_at."
                )
            if not any(
                item.review_status == "approved" for item in self.media
            ):
                raise ValueError(
                    "Approved activities require approved demonstration media."
                )
            if not self.instructions or not self.stop_conditions:
                raise ValueError(
                    "Approved activities require reviewed instructions and stop conditions."
                )
        return self


class ActivityMediaResponse(BaseModel):
    media_type: str
    media_url: str
    thumbnail_url: str | None = None
    alt_text: str
    caption: str | None = None


class ActivityCard(BaseModel):
    id: str
    version: int
    title: str
    summary: str
    duration_text: str | None = None
    intensity: str
    personalized_intro: str = Field(max_length=500)
    instructions: list[str]
    precautions: list[str]
    stop_conditions: list[str]
    media: list[ActivityMediaResponse] = Field(default_factory=list)


class ActivitySelection(BaseModel):
    activity_id: str = Field(max_length=100)
    personalized_intro: str = Field(max_length=500)
    concise_reason: str = Field(max_length=300)


class ActivityActionRequest(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=100)
    action: ActivityAction
    reason: str | None = Field(default=None, max_length=500)