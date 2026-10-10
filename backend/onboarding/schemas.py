from typing import Any

from pydantic import BaseModel, Field


class OnboardingSubmission(BaseModel):
    """Payload submitted when a user completes onboarding and optionally chooses an avatar."""
    persona_values: dict[str, Any]
    # None means the user deliberately selected "No picture".
    catalog_avatar_id: str | None = None


class OnboardingStatusResponse(BaseModel):
    """Current onboarding completion state and any saved persona/avatar payloads."""
    completed: bool
    persona: dict[str, Any] | None = None
    avatar: dict[str, Any] | None = None


class OnboardingResultResponse(BaseModel):
    """Result returned after onboarding is completed successfully."""
    completed: bool
    persona: dict[str, Any]
    avatar: dict[str, Any]