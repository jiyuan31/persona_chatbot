import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from .models import (
    ActivityCard,
    ActivityMediaResponse,
    ActivityReadiness,
    ReadinessStatus,
)
from .policy import ReadinessDecision, evaluate_activity_readiness
from .repository import ActivityRepository
from .selector import ActivitySelector

logger = logging.getLogger(__name__)


class ActivityRecommendationResult:
    def __init__(
        self,
        *,
        card: ActivityCard | None = None,
        readiness_question: str | None = None,
        missing_field: str | None = None,
        professional_message: str | None = None,
        unavailable: bool = False,
    ) -> None:
        self.card = card
        self.readiness_question = readiness_question
        self.missing_field = missing_field
        self.professional_message = professional_message
        self.unavailable = unavailable


class ActivityService:
    def __init__(
        self,
        *,
        repository: ActivityRepository,
        selector: ActivitySelector,
    ) -> None:
        self.repository = repository
        self.selector = selector

    async def recommend(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        user_message: str,
        locale: str,
        readiness: ActivityReadiness,
        categories: list[str] | None = None,
    ) -> ActivityRecommendationResult:
        try:
            return await self._recommend(
                session=session,
                user_id=user_id,
                conversation_id=conversation_id,
                user_message=user_message,
                locale=locale,
                readiness=readiness,
                categories=categories,
            )
        except Exception:
            logger.exception("Activity recommendation was unavailable.")
            return ActivityRecommendationResult(unavailable=True)

    async def _recommend(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        user_message: str,
        locale: str,
        readiness: ActivityReadiness,
        categories: list[str] | None,
    ) -> ActivityRecommendationResult:
        async with session.begin():
            activities = await self.repository.list_approved(
                session=session,
                locale=locale,
                user_id=user_id,
            )
        if categories:
            activities = [
                activity
                for activity in activities
                if activity["category"] in categories
            ]

        eligible: list[dict[str, Any]] = []
        missing: list[ReadinessDecision] = []
        professional_review = False
        not_eligible = False
        for activity in activities:
            decision = evaluate_activity_readiness(
                activity=activity,
                readiness=readiness,
            )
            if decision.status == ReadinessStatus.ELIGIBLE:
                eligible.append(activity)
            elif decision.status == ReadinessStatus.NEEDS_INFORMATION:
                missing.append(decision)
            elif decision.status == ReadinessStatus.PROFESSIONAL_REVIEW:
                professional_review = True
            elif decision.status == ReadinessStatus.NOT_ELIGIBLE:
                not_eligible = True

        if not eligible:
            if missing:
                decision = missing[0]
                return ActivityRecommendationResult(
                    readiness_question=decision.message,
                    missing_field=decision.missing_field,
                )
            if professional_review:
                return ActivityRecommendationResult(
                    professional_message=(
                        "Given what you shared, I can’t suggest an "
                        "activity. Please check with a healthcare "
                        "professional before starting."
                    )
                )
            if not_eligible:
                return ActivityRecommendationResult(
                    professional_message=(
                        "I don’t have a reviewed activity that fits "
                        "what you told me. I won’t suggest a different "
                        "movement without an eligible option."
                    )
                )
            return ActivityRecommendationResult(unavailable=True)

        selection = await self.selector.select(
            user_message=user_message,
            candidates=eligible,
        )
        selected = next(
            (
                item
                for item in eligible
                if item["id"] == selection.activity_id
            ),
            None,
        )
        if selected is None:
            return ActivityRecommendationResult(unavailable=True)

        async with session.begin():
            activity = await self.repository.get_approved_by_id(
                session=session,
                activity_id=selected["id"],
            )
            if activity is None:
                return ActivityRecommendationResult(unavailable=True)
            await self.repository.record_action(
                session=session,
                user_id=user_id,
                conversation_id=conversation_id,
                activity=activity,
                action="shown",
            )

        card = ActivityCard(
            id=activity["id"],
            version=activity["version"],
            title=activity["title"],
            summary=activity["summary"],
            duration_text=activity["duration_text"],
            intensity=activity["intensity"],
            personalized_intro=(
                selection.personalized_intro.strip()
                or "Here is one optional activity you could consider."
            ),
            instructions=activity["instructions"],
            precautions=activity["precautions"],
            stop_conditions=activity["stop_conditions"],
            media=[ActivityMediaResponse(**item) for item in activity["media"]],
        )
        return ActivityRecommendationResult(card=card)