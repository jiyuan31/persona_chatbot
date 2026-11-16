"""Approved articles people can browse on *Support and resources*.

Only resources a reviewer opted in with ``metadata.browse_section`` are
listed, so health topics such as nutrition or sleep stay chat-only. The same
rules as chat grounding apply: approved, in the user's locale and not past
``review_due_at``.
"""

import re
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import KnowledgeChunk, KnowledgeResource

ArticleSection = Literal["learn", "respite"]
ARTICLE_SECTIONS: tuple[str, ...] = ("learn", "respite")


class BrowseArticle(BaseModel):
    id: str
    title: str
    publisher: str
    source_url: str
    section: ArticleSection
    # The first sentence of our own summary of the page.
    summary: str
    reviewed_at: datetime | None = None


class BrowseArticleList(BaseModel):
    locale: str
    articles: list[BrowseArticle]


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def first_sentence(text: str) -> str:
    """The first sentence of ``text``, or all of it when it has only one."""
    return _SENTENCE_END.split(text.strip(), maxsplit=1)[0]


async def list_articles(
    *,
    session: AsyncSession,
    locale: str,
    now: datetime | None = None,
) -> list[BrowseArticle]:
    now = now or datetime.now(UTC)
    resources = (
        await session.execute(
            select(KnowledgeResource)
            .where(
                KnowledgeResource.status == "approved",
                KnowledgeResource.locale == locale,
                or_(
                    KnowledgeResource.review_due_at.is_(None),
                    KnowledgeResource.review_due_at > now,
                ),
            )
            .order_by(KnowledgeResource.title)
        )
    ).scalars().all()
    chosen = [
        r for r in resources if (r.resource_metadata or {}).get("browse_section") in ARTICLE_SECTIONS
    ]
    if not chosen:
        return []

    first_chunks = {
        chunk.resource_id: chunk.content
        for chunk in (
            await session.execute(
                select(KnowledgeChunk).where(
                    KnowledgeChunk.resource_id.in_([r.id for r in chosen]),
                    KnowledgeChunk.chunk_index == 0,
                )
            )
        ).scalars()
    }
    return [
        BrowseArticle(
            id=r.external_id,
            title=r.title,
            publisher=r.publisher,
            source_url=r.source_url,
            section=r.resource_metadata["browse_section"],
            summary=first_sentence(first_chunks.get(r.id, "")),
            reviewed_at=r.reviewed_at,
        )
        for r in chosen
    ]
