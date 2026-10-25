import re
from datetime import UTC, datetime

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import KnowledgeChunk, KnowledgeResource
from .models import RetrievedKnowledgeChunk


# Words too common to say anything about which chunk is relevant.
STOPWORDS = {
    "a", "about", "am", "an", "and", "any", "are", "be", "can", "could",
    "do", "does", "for", "from", "get", "good", "have", "how", "i", "in",
    "is", "it", "me", "my", "of", "on", "or", "should", "so", "some",
    "that", "the", "there", "this", "to", "what", "when", "which", "with",
    "would", "you", "your",
}

# Score given to a chunk that only matched the requested topic. The query
# plan already chose the topic from health keywords, so a reviewed chunk in
# that topic is still relevant even when it shares no words with the query.
TOPIC_MATCH_SCORE = 0.05


def extract_search_terms(query: str) -> list[str]:
    """Return lowercase, lightly stemmed, de-duplicated query terms."""
    terms: list[str] = []
    for word in re.findall(r"[a-z]+", query.lower()):
        if word in STOPWORDS or len(word) < 3:
            continue
        for suffix in ("ing", "ed", "es", "s"):
            if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                word = word[: -len(suffix)]
                break
        if word not in terms:
            terms.append(word)
    return terms


class KnowledgeRepository:
    async def search_full_text(
        self,
        *,
        session: AsyncSession,
        query: str,
        locale: str,
        topics: list[str] | None = None,
        limit: int = 6,
    ) -> list[RetrievedKnowledgeChunk]:
        if session.get_bind().dialect.name == "sqlite":
            return await self._search_sqlite(
                session=session,
                query=query,
                locale=locale,
                topics=topics,
                limit=limit,
            )
        return await self._search_postgresql(
            session=session,
            query=query,
            locale=locale,
            topics=topics,
            limit=limit,
        )

    async def _search_sqlite(
        self,
        *,
        session: AsyncSession,
        query: str,
        locale: str,
        topics: list[str] | None,
        limit: int,
    ) -> list[RetrievedKnowledgeChunk]:
        """Term-matching search for SQLite, which has no to_tsvector.

        Approved resources are a small curated set, so candidates are
        filtered in SQL and ranked in Python by the share of query terms
        found in the chunk heading and content.
        """
        terms = extract_search_terms(query)
        if not terms and not topics:
            return []

        searchable = func.lower(
            func.coalesce(KnowledgeChunk.heading, "")
            + " "
            + KnowledgeChunk.content
        )
        statement = (
            select(KnowledgeChunk, KnowledgeResource)
            .join(
                KnowledgeResource,
                KnowledgeResource.id == KnowledgeChunk.resource_id,
            )
            .where(
                KnowledgeResource.status == "approved",
                KnowledgeResource.locale == locale,
                or_(
                    KnowledgeResource.review_due_at.is_(None),
                    KnowledgeResource.review_due_at > datetime.now(UTC),
                ),
            )
            .order_by(
                KnowledgeResource.external_id,
                KnowledgeChunk.chunk_index,
            )
        )
        if topics:
            statement = statement.where(KnowledgeResource.topic.in_(topics))
        else:
            statement = statement.where(
                or_(*(searchable.contains(term) for term in terms))
            )

        result = await session.execute(statement)
        scored: list[RetrievedKnowledgeChunk] = []
        for chunk, resource in result.all():
            haystack = f"{chunk.heading or ''} {chunk.content}".lower()
            hits = sum(1 for term in terms if term in haystack)
            score = hits / len(terms) if terms else 0.0
            if topics:
                score += TOPIC_MATCH_SCORE
            if score <= 0:
                continue
            scored.append(
                RetrievedKnowledgeChunk(
                    chunk_id=str(chunk.id),
                    resource_id=str(resource.id),
                    external_id=resource.external_id,
                    title=resource.title,
                    publisher=resource.publisher,
                    source_url=resource.source_url,
                    topic=resource.topic,
                    locale=resource.locale,
                    heading=chunk.heading,
                    content=chunk.content,
                    reviewed_at=resource.reviewed_at,
                    score=score,
                )
            )

        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:limit]

    async def _search_postgresql(
        self,
        *,
        session: AsyncSession,
        query: str,
        locale: str,
        topics: list[str] | None,
        limit: int,
    ) -> list[RetrievedKnowledgeChunk]:
        topic_filter = ""
        parameters: dict[str, object] = {
            "query": query,
            "locale": locale,
            "limit": limit,
        }

        if topics:
            topic_filter = "AND r.topic = ANY(:topics)"
            parameters["topics"] = topics

        statement = text(f"""
            SELECT
                c.id AS chunk_id,
                r.id AS resource_id,
                r.external_id,
                r.title,
                r.publisher,
                r.source_url,
                r.topic,
                r.locale,
                r.reviewed_at,
                c.heading,
                c.content,
                ts_rank_cd(
                    to_tsvector(
                        'english',
                        coalesce(c.heading, '') || ' ' || c.content
                    ),
                    websearch_to_tsquery('english', :query)
                ) AS score
            FROM knowledge_chunks c
            JOIN knowledge_resources r
                ON r.id = c.resource_id
            WHERE
                r.status = 'approved'
                AND r.locale = :locale
                AND (
                    r.review_due_at IS NULL
                    OR r.review_due_at > NOW()
                )
                {topic_filter}
                AND to_tsvector(
                    'english',
                    coalesce(c.heading, '') || ' ' || c.content
                ) @@ websearch_to_tsquery('english', :query)
            ORDER BY score DESC
            LIMIT :limit
        """)

        result = await session.execute(statement, parameters)
        return [
            RetrievedKnowledgeChunk(
                chunk_id=str(row.chunk_id),
                resource_id=str(row.resource_id),
                external_id=row.external_id,
                title=row.title,
                publisher=row.publisher,
                source_url=row.source_url,
                topic=row.topic,
                locale=row.locale,
                heading=row.heading,
                content=row.content,
                reviewed_at=row.reviewed_at,
                score=float(row.score),
            )
            for row in result
        ]
