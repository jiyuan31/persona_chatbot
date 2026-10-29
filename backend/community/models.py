from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl, model_validator


# "forum": an online community where members post and message each other,
# run by its members rather than led by the organization. The page shows
# these apart, with their own safety note.
GroupFormat = Literal["in_person", "phone", "online", "forum"]
GroupTopic = Literal[
    "friendship", "activities", "learning", "caregivers", "grief", "volunteering"
]
GroupCost = Literal["free", "low_cost", "varies"]
GroupStatus = Literal["draft", "under_review", "approved", "retired"]


class CommunityGroupInput(BaseModel):
    """One file under ``resources/groups``: a real group run by someone else."""

    external_id: str = Field(min_length=1, max_length=150)
    name: str = Field(min_length=1, max_length=300)
    organization: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=600)
    formats: list[GroupFormat] = Field(min_length=1)
    topics: list[GroupTopic] = Field(default_factory=list)
    cost: GroupCost
    how_to_join: str = Field(min_length=1, max_length=400)
    phone: str | None = Field(default=None, max_length=50)
    website: HttpUrl
    area: str = Field(min_length=1, max_length=300)
    hours: str | None = Field(default=None, max_length=300)
    eligibility: str | None = Field(default=None, max_length=300)
    locale: str = Field(max_length=20)
    # The official page where a person checked the phone number, hours and
    # who can join.
    source_url: HttpUrl

    status: GroupStatus
    version: int = Field(ge=1)
    reviewed_at: datetime | None = None
    review_due_at: datetime | None = None
    reviewed_by: str | None = Field(default=None, max_length=255)

    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _approved_needs_a_review(self) -> "CommunityGroupInput":
        # A phone number or website shown to older adults must have been
        # checked by a person, and checked again before it goes stale.
        if self.status == "approved" and not (
            self.reviewed_by and self.reviewed_at and self.review_due_at
        ):
            raise ValueError(
                "An approved group needs reviewed_by, reviewed_at and review_due_at."
            )
        return self


class CommunityGroupOut(BaseModel):
    id: str
    name: str
    organization: str
    description: str
    formats: list[str]
    topics: list[str]
    cost: str
    how_to_join: str
    phone: str | None = None
    website: str
    area: str
    hours: str | None = None
    eligibility: str | None = None
    reviewed_at: datetime | None = None


class CommunityGroupList(BaseModel):
    locale: str
    groups: list[CommunityGroupOut]
