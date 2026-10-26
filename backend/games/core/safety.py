from ...safety.models import SafetyAssessment
from ...safety.service import SafetyService


class GameSafetyService:
    """Reuse the application's safety pipeline for free-text game actions."""

    def __init__(self, safety_service: SafetyService | None) -> None:
        self.safety_service = safety_service

    async def check_user_input(
        self,
        *,
        text: str,
        use_classifier: bool = True,
    ) -> SafetyAssessment | None:
        """`use_classifier=False` runs the keyword rules only (no model call),
        for text the game has judged to be a constrained attempt at its answer."""
        if self.safety_service is None:
            return None
        return await self.safety_service.assess(
            user_message=text,
            recent_history=[],
            use_classifier=use_classifier,
        )