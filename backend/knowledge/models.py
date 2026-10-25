from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, HttpUrl


class ResourceSectionInput(BaseModel):
    heading: str | None = Field(default=None, max_length=500)
    content: str = Field(min_length=1, max_length=20_000)


class KnowledgeResourceInput(BaseModel):
    external_id: str = Field(min_length=1, max_length=150)
    title: str = Field(max_length=500)
    publisher: str = Field(max_length=300)
    source_url: HttpUrl

    topic: str = Field(max_length=100)
    locale: str = Field(default="en-SG", max_length=20)
    audience: str = Field(default="older_adults", max_length=100)

    status: str
    version: int = Field(ge=1)

    published_date: date | None = None
    reviewed_at: datetime | None = None
    review_due_at: datetime | None = None
    reviewed_by: str | None = None
    license_notes: str | None = None

    metadata: dict[str, Any] = Field(default_factory=dict)
    sections: list[ResourceSectionInput] = Field(min_length=1)


class RetrievedKnowledgeChunk(BaseModel):
    chunk_id: str
    resource_id: str
    external_id: str

    title: str
    publisher: str
    source_url: str
    topic: str
    locale: str

    heading: str | None = None
    content: str
    # When a person last checked the resource against its source.
    reviewed_at: datetime | None = None

    score: float = 0.0


class KnowledgeCitation(BaseModel):
    source_id: str
    title: str
    publisher: str
    url: str
    reviewed_at: datetime | None = None
