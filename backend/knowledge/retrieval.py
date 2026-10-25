from sqlalchemy.ext.asyncio import AsyncSession

from .models import RetrievedKnowledgeChunk
from .policy import KnowledgeNeed, KnowledgeQueryPlan, build_query_plan
from .repository import KnowledgeRepository


class KnowledgeRetrievalService:
    def __init__(self, repository: KnowledgeRepository) -> None:
        self.repository = repository

    async def retrieve(
        self,
        *,
        session: AsyncSession,
        user_message: str,
        locale: str,
        limit: int = 6,
        analysis_topics: list[str] | None = None,
        analysis_query: str | None = None,
    ) -> list[RetrievedKnowledgeChunk]:
        plan = build_query_plan(
            user_message=user_message,
            locale=locale,
            analysis_topics=analysis_topics,
            analysis_query=analysis_query,
        )
        return await self.search(session=session, plan=plan, limit=limit)

    async def search(
        self,
        *,
        session: AsyncSession,
        plan: KnowledgeQueryPlan,
        limit: int = 6,
    ) -> list[RetrievedKnowledgeChunk]:
        """Run an already-built query plan."""
        if plan.need == KnowledgeNeed.NONE:
            return []

        chunks = await self.repository.search_full_text(
            session=session,
            query=plan.search_query,
            locale=plan.locale,
            topics=plan.topics,
            limit=limit,
        )

        return [chunk for chunk in chunks if chunk.score > 0.01]


knowledge_repository = KnowledgeRepository()
knowledge_service = KnowledgeRetrievalService(repository=knowledge_repository)
