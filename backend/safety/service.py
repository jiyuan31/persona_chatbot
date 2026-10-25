import asyncio
from typing import Any

from .classifier import SafetyClassifier
from .models import (
    PersonAtRisk,
    SafetyAssessment,
    SafetyCategory,
    SafetyClassification,
    SafetyLevel,
)
from .policy import determine_final_level, determine_person_at_risk
from .resources import SafetyResources
from .responses import build_safety_response
from .rules import run_safety_rules, third_party_pronoun


# Added to the caution context for the reply, keyed by (who, category);
# a None category applies to every category.
CAUTION_CONTEXT_EXTRA: dict[
    tuple[PersonAtRisk, SafetyCategory | None],
    str,
] = {
    (PersonAtRisk.UNCLEAR, None): (
        " It is not clear whether this is about the user or the person "
        "they care for, and the user has already been asked. Do not "
        "assume either, and do not ask another question."
    ),
    (PersonAtRisk.USER, SafetyCategory.CAREGIVER_STRAIN): (
        " The user sounds worn out from caregiving. Acknowledge how hard "
        "it is without judgment and keep the focus on their own "
        "wellbeing; do not suggest they are failing the person they "
        "care for."
    ),
    (PersonAtRisk.CARE_RECIPIENT, None): (
        " The concern is about the person the user cares for, not the "
        "user: speak about helping them."
    ),
}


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
        use_classifier: bool = True,
        caregiver_context: str | None = None,
        resources: SafetyResources | None = None,
    ) -> SafetyAssessment:
        """Assess the message with rule checks and model classification before responding.

        ``use_classifier=False`` runs the rule checks only. It is meant for
        fixed control phrases (such as "Pause here") that cannot carry risk
        content, so they need no model call.

        ``caregiver_context`` (``caregiver_profile_context(profile)``,
        rendered once per turn by the caller) lets a caregiver's "Mom fell"
        be answered as a third-party emergency ("stay with her") rather than
        as if the user had fallen. None for non-caregivers.
        """
        rule_matches = run_safety_rules(user_message)
        if not use_classifier:
            classification = SafetyClassification(
                level=SafetyLevel.NONE,
                category=SafetyCategory.NONE,
                concise_reason="Classifier skipped for a control phrase; rule result used.",
            )
        else:
            classification = await self._classify(
                user_message=user_message,
                recent_history=recent_history,
                caregiver_context=caregiver_context,
            )

        level, category, source = determine_final_level(
            rule_matches=rule_matches,
            classification=classification,
        )
        person_at_risk = determine_person_at_risk(
            level=level,
            rule_matches=rule_matches,
            classification=classification,
            caregiver=caregiver_context is not None,
        )
        return self._assessment(
            level=level,
            category=category,
            source=source,
            rule_matches=rule_matches,
            classification=classification,
            person_at_risk=person_at_risk,
            pronoun=third_party_pronoun(user_message),
            # The user's country, when known; else the deployment default.
            resources=resources or self.resources,
        )

    async def _classify(
        self,
        *,
        user_message: str,
        recent_history: list[dict[str, Any]],
        caregiver_context: str | None = None,
    ) -> SafetyClassification:
        try:
            classification = await asyncio.wait_for(
                self.classifier.classify(
                    user_message=user_message,
                    recent_history=recent_history,
                    # Only passed for caregivers, so classifiers without
                    # the argument keep working for everyone else.
                    **(
                        {"caregiver_context": caregiver_context}
                        if caregiver_context is not None
                        else {}
                    ),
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
        return classification

    def _assessment(
        self,
        *,
        level: SafetyLevel,
        category: SafetyCategory,
        source: Any,
        rule_matches: Any,
        classification: SafetyClassification,
        person_at_risk: PersonAtRisk = PersonAtRisk.USER,
        pronoun: str = "them",
        resources: SafetyResources | None = None,
    ) -> SafetyAssessment:
        resources = resources or self.resources
        if level == SafetyLevel.NONE:
            return SafetyAssessment(
                level=level,
                category=category,
                person_at_risk=person_at_risk,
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
                person_at_risk=person_at_risk,
                source=source,
                rule_matches=rule_matches,
                classifier_result=classification,
                bypass_normal_chat=True,
                needs_human_review=True,
                response_message=build_safety_response(
                    level=level,
                    category=category,
                    resources=resources,
                    subject=person_at_risk,
                    pronoun=pronoun,
                    user_can_act=classification.user_can_act,
                ),
            )

        return SafetyAssessment(
            level=level,
            category=category,
            person_at_risk=person_at_risk,
            source=source,
            rule_matches=rule_matches,
            classifier_result=classification,
            bypass_normal_chat=False,
            needs_human_review=False,
            response_message=build_safety_response(
                level=level,
                category=category,
                resources=resources,
                subject=person_at_risk,
                pronoun=pronoun,
                user_can_act=classification.user_can_act,
            ),
            permitted_gmmar_context=(
                "A safety caution is active. Do not diagnose, "
                "recommend medication changes, or provide "
                "individualized treatment advice. General, low-risk "
                "wellness information and suggestions are allowed; "
                "do not present them as treatment for a condition. "
                "Encourage appropriate professional support when relevant."
                + CAUTION_CONTEXT_EXTRA.get(
                    (person_at_risk, category),
                    CAUTION_CONTEXT_EXTRA.get((person_at_risk, None), ""),
                )
            ),
        )
