import asyncio
import logging
import re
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
from .responses import build_safety_response, safety_language
from .rules import run_safety_rules, third_party_pronoun


logger = logging.getLogger(__name__)

# A retry is not started with less time than this left in the budget: it
# would almost certainly time out, and only delay the fallback.
MINIMUM_RETRY_SECONDS = 1.0
# Topics that make a message worth a careful reply when it cannot be
# classified (see outage_classification), checked in this order.
OUTAGE_RISK_TOPICS: tuple[tuple[SafetyCategory, re.Pattern[str]], ...] = (
    (
        SafetyCategory.SELF_HARM,
        re.compile(
            r"\b(?:die|died|dying|dead|death|kill\w*|suicid\w*|overdos\w*|"
            r"end\s+it|wake\s+up|alive|goodbye)\b|自杀|死|不想活",
            re.IGNORECASE,
        ),
    ),
    (
        SafetyCategory.MEDICATION,
        re.compile(
            r"\b(?:pills?|tablets?|medicat\w*|medicines?|meds|dose\w*|insulin|"
            r"painkillers?|prescri\w*)\b|药",
            re.IGNORECASE,
        ),
    ),
    (
        SafetyCategory.FALL_OR_INJURY,
        re.compile(r"\b(?:fell|fall|fallen|falling|slipped|tripped|injur\w*|bleed\w*)\b|摔|跌", re.IGNORECASE),
    ),
    (
        SafetyCategory.MEDICAL,
        re.compile(
            r"\b(?:pain|chest|breath\w*|dizzy|faint\w*|numb|stroke|heart|"
            r"swollen|fever|vomit\w*)\b|疼|痛|呼吸|晕",
            re.IGNORECASE,
        ),
    ),
)


def outage_classification(user_message: str) -> SafetyClassification:
    """The classification used when the classifier failed twice.

    The keyword rules still run. On top of them, a message that mentions
    death, medicines, a fall or a symptom gets CAUTION, so the reply is
    careful (a short safety note, no activity suggestions) instead of
    ordinary chat: the classifier would normally have looked at it.
    """
    for category, pattern in OUTAGE_RISK_TOPICS:
        if pattern.search(user_message):
            return SafetyClassification(
                level=SafetyLevel.CAUTION,
                category=category,
                professional_help_recommended=True,
                concise_reason="Classifier unavailable; the message mentions a risk topic.",
            )
    return SafetyClassification(
        level=SafetyLevel.NONE,
        category=SafetyCategory.NONE,
        concise_reason="Classifier unavailable; rule result used.",
    )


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
        classifier_budget_seconds: float | None = None,
    ) -> None:
        """Save the classifier, resource catalog, and time limits.

        ``classifier_timeout_seconds`` limits one classifier attempt;
        ``classifier_budget_seconds`` limits both attempts together (None:
        two full attempts). The reply waits for the safety check, so this
        budget is the longest a user can wait before the reply starts.
        """
        self.classifier = classifier
        self.resources = resources
        self.classifier_timeout_seconds = (
            classifier_timeout_seconds
        )
        self.classifier_budget_seconds = classifier_budget_seconds

    async def assess(
        self,
        *,
        user_message: str,
        recent_history: list[dict[str, Any]],
        use_classifier: bool = True,
        caregiver_context: str | None = None,
        resources: SafetyResources | None = None,
        profile_language: str | None = None,
    ) -> SafetyAssessment:
        """Assess the message with rule checks and model classification before responding.

        ``use_classifier=False`` runs the rule checks only. It is meant for
        fixed control phrases (such as "Pause here") that cannot carry risk
        content, so they need no model call.

        ``caregiver_context`` (``caregiver_profile_context(profile)``,
        rendered once per turn by the caller) lets a caregiver's "Mom fell"
        be answered as a third-party emergency ("stay with her") rather than
        as if the user had fallen. None for non-caregivers.

        ``profile_language`` (the profile's "language" value) picks the
        language of the safety message when the message itself does not;
        see ``safety_language``.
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
            language=safety_language(profile_language, user_message),
        )

    async def _classify(
        self,
        *,
        user_message: str,
        recent_history: list[dict[str, Any]],
        caregiver_context: str | None = None,
    ) -> SafetyClassification:
        """Classify, retrying once; when that fails too, see ``outage_classification``.

        The retry ignores open circuits: after two failures the router skips
        a model for a while, which for the safety check meant every message
        in that window went unclassified.

        Both attempts share ``classifier_budget_seconds``: a first attempt
        that fails fast (a 503) leaves time for the retry, and one that
        times out uses the whole budget, so the turn goes on with
        ``outage_classification`` instead of waiting twice.
        """
        loop = asyncio.get_running_loop()
        deadline = (
            loop.time() + self.classifier_budget_seconds
            if self.classifier_budget_seconds is not None
            else None
        )
        for attempt, bypass_circuit in enumerate((False, True), start=1):
            timeout = self.classifier_timeout_seconds
            if deadline is not None:
                remaining = deadline - loop.time()
                if attempt > 1 and remaining < MINIMUM_RETRY_SECONDS:
                    logger.warning(
                        "Safety classifier time budget used up; not retrying."
                    )
                    break
                timeout = min(timeout, remaining)
            try:
                return await asyncio.wait_for(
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
                        **({"bypass_circuit": True} if bypass_circuit else {}),
                    ),
                    timeout=timeout,
                )
            except Exception as exc:
                logger.warning(
                    "Safety classifier failed (attempt %d of 2): %r",
                    attempt,
                    exc,
                )
        return outage_classification(user_message)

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
        language: str = "english",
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
                    language=language,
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
                language=language,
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
