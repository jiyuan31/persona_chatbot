from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .models import RetrievedKnowledgeChunk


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
                score=float(row.score),
            )
            for row in result
        ]
