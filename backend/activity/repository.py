from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import (
    Activity,
    ActivityInteraction,
    ActivityMedia,
)


class ActivityRepository:
    async def list_approved(
        self,
        *,
        session: AsyncSession,
        locale: str,
        user_id: str,
        declined_days: int = 30,
    ) -> list[dict[str, Any]]:
        now = datetime.now(UTC)
        active_media = exists(
            select(ActivityMedia.id).where(
                ActivityMedia.activity_id == Activity.id,
                ActivityMedia.media_type == "image",
                ActivityMedia.review_status == "approved",
                ActivityMedia.reviewer.is_not(None),
                ActivityMedia.reviewed_at.is_not(None),
                or_(
                    ActivityMedia.review_due_at.is_(None),
                    ActivityMedia.review_due_at > now,
                ),
            )
        )
        statement = select(Activity).where(
            Activity.status == "approved",
            Activity.locale == locale,
            Activity.reviewer.is_not(None),
            Activity.reviewed_at.is_not(None),
            or_(Activity.review_due_at.is_(None), Activity.review_due_at > now),
            active_media,
        )
        result = await session.execute(statement)
        activities = list(result.scalars())

        declined_statement = select(
            ActivityInteraction.activity_id
        ).where(
            ActivityInteraction.user_id == user_id,
            ActivityInteraction.action == "declined",
            ActivityInteraction.created_at
            >= now - timedelta(days=declined_days),
        )
        declined_result = await session.execute(declined_statement)
        declined_ids = set(declined_result.scalars())

        return [
            self._activity_summary(activity)
            for activity in activities
            if activity.id not in declined_ids
        ]

    async def get_approved_by_id(
        self,
        *,
        session: AsyncSession,
        activity_id: str,
    ) -> dict[str, Any] | None:
        now = datetime.now(UTC)
        activity_statement = select(Activity).where(
            Activity.id == activity_id,
            Activity.status == "approved",
            Activity.reviewer.is_not(None),
            Activity.reviewed_at.is_not(None),
            or_(Activity.review_due_at.is_(None), Activity.review_due_at > now),
        )
        result = await session.execute(activity_statement)
        activity = result.scalar_one_or_none()
        if activity is None:
            return None

        media_statement = (
            select(ActivityMedia)
            .where(
                ActivityMedia.activity_id == activity_id,
                ActivityMedia.media_type == "image",
                ActivityMedia.review_status == "approved",
                ActivityMedia.reviewer.is_not(None),
                ActivityMedia.reviewed_at.is_not(None),
                or_(
                    ActivityMedia.review_due_at.is_(None),
                    ActivityMedia.review_due_at > now,
                ),
            )
            .order_by(ActivityMedia.display_order)
        )
        media_result = await session.execute(media_statement)
        media = list(media_result.scalars())
        if not media:
            return None

        values = self._activity_summary(activity)
        values.update(
            instructions=list(activity.instructions),
            precautions=list(activity.precautions),
            stop_conditions=list(activity.stop_conditions),
            media=[
                {
                    "media_type": item.media_type,
                    "media_url": item.media_url,
                    "thumbnail_url": item.thumbnail_url,
                    "alt_text": item.alt_text,
                    "caption": item.caption,
                }
                for item in media
            ],
        )
        return values

    async def has_action(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        activity_id: str,
        action: str,
    ) -> bool:
        result = await session.execute(
            select(ActivityInteraction.id)
            .where(
                ActivityInteraction.user_id == user_id,
                ActivityInteraction.conversation_id == conversation_id,
                ActivityInteraction.activity_id == activity_id,
                ActivityInteraction.action == action,
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def record_action(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        activity: dict[str, Any],
        action: str,
        reason: str | None = None,
    ) -> None:
        prerequisites = {
            "accepted": "shown",
            "later": "shown",
            "declined": "shown",
            "started": "accepted",
            "completed": "started",
            "stopped": "started",
        }
        prerequisite = prerequisites.get(action)
        if prerequisite is not None and not await self.has_action(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
            activity_id=activity["id"],
            action=prerequisite,
        ):
            raise ValueError(
                f"Activity action '{action}' requires '{prerequisite}'."
            )

        session.add(
            ActivityInteraction(
                user_id=user_id,
                conversation_id=conversation_id,
                activity_id=activity["id"],
                activity_version=activity["version"],
                action=action,
                reason=reason,
                created_at=datetime.now(UTC),
            )
        )
        await session.flush()

    @staticmethod
    def _activity_summary(activity: Activity) -> dict[str, Any]:
        return {
            "id": activity.id,
            "version": activity.version,
            "title": activity.title,
            "category": activity.category,
            "locale": activity.locale,
            "summary": activity.summary,
            "duration_text": activity.duration_text,
            "intensity": activity.intensity,
            "eligibility_rules": dict(activity.eligibility_rules),
        }