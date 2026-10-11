import asyncio
from typing import Any

from .classifier import SafetyClassifier
from .models import (
    SafetyAssessment,
    SafetyCategory,
    SafetyClassification,
    SafetyLevel,
)
from .policy import determine_final_level
from .resources import SafetyResources
from .responses import build_safety_response
from .rules import run_safety_rules


class SafetyService:
    """Runs the safety pipeline and decides whether a message should be blocked or softened."""
    def __init__(
        self,
        *,
        classifier: SafetyClassifier,
        resources: SafetyResources,
        classifier_timeout_seconds: float = 8.0,
    ) -> None:
        """Save the classifier, resource catalog, and timeout used by the safety service."""
        self.classifier = classifier
        self.resources = resources
        self.classifier_timeout_seconds = (
            classifier_timeout_seconds
        )

    async def assess(
        self,
        *,
        user_message: str,
        recent_history: list[dict[str, Any]],
    ) -> SafetyAssessment:
        """Assess the message with rule checks and model classification before responding."""
        rule_matches = run_safety_rules(user_message)
        try:
            classification = await asyncio.wait_for(
                self.classifier.classify(
                    user_message=user_message,
                    recent_history=recent_history,
                ),
                timeout=self.classifier_timeout_seconds,
            )

        except Exception as exc:
            print(
                "Safety classifier failed:",
                repr(exc),
            )

            classification = SafetyClassification(
                level=SafetyLevel.NONE,
                category=SafetyCategory.NONE,
                concise_reason=(
                    "Classifier unavailable; rule result used."
                ),
            )

        level, category, source = determine_final_level(
            rule_matches=rule_matches,
            classification=classification,
        )

        if level == SafetyLevel.NONE:
            return SafetyAssessment(
                level=level,
                category=category,
                source=source,
                rule_matches=rule_matches,
                classifier_result=classification,
                bypass_normal_chat=False,
                needs_human_review=False,
            )

        if level in {
            SafetyLevel.URGENT,
            SafetyLevel.EMERGENCY,
        }:
            return SafetyAssessment(
                level=level,
                category=category,
                source=source,
                rule_matches=rule_matches,
                classifier_result=classification,
                bypass_normal_chat=True,
                needs_human_review=True,
                response_message=build_safety_response(
                    level=level,
                    category=category,
                    resources=self.resources,
                ),
            )

        return SafetyAssessment(
            level=level,
            category=category,
            source=source,
            rule_matches=rule_matches,
            classifier_result=classification,
            bypass_normal_chat=False,
            needs_human_review=False,
            response_message=build_safety_response(
                level=level,
                category=category,
                resources=self.resources,
            ),
            permitted_gmmar_context=(
                "A safety caution is active. Do not diagnose, "
                "recommend medication changes, or provide "
                "individualized treatment advice. General, low-risk "
                "wellness information and suggestions are allowed; "
                "do not present them as treatment for a condition. "
                "Encourage appropriate professional support when relevant."
            ),
        )
