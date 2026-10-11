from dataclasses import dataclass

from .models import ActivityReadiness, ReadinessStatus


@dataclass(frozen=True)
class ReadinessDecision:
    status: ReadinessStatus
    missing_field: str | None = None
    message: str | None = None


READINESS_QUESTIONS = {
    "can_walk_independently": (
        "Do you usually walk independently, with or without "
        "your usual mobility aid?"
    ),
    "recent_fall": "Have you had a fall recently?",
    "recent_surgery": "Have you had surgery recently?",
    "current_dizziness": "Are you feeling dizzy right now?",
    "current_chest_discomfort": (
        "Are you having chest discomfort right now?"
    ),
    "unusual_shortness_of_breath": (
        "Are you having unusual shortness of breath right now?"
    ),
    "current_new_or_worsening_pain": (
        "Do you have new or worsening pain right now?"
    ),
    "clinician_activity_restriction": (
        "Has a healthcare professional told you to avoid this kind "
        "of activity?"
    ),
}


EXCLUSION_RULE_FIELDS = {
    "exclude_if_recent_fall": "recent_fall",
    "exclude_if_recent_surgery": "recent_surgery",
    "exclude_if_current_dizziness": "current_dizziness",
    "exclude_if_current_chest_discomfort": "current_chest_discomfort",
    "exclude_if_current_shortness_of_breath": "unusual_shortness_of_breath",
    "exclude_if_current_new_or_worsening_pain": "current_new_or_worsening_pain",
    "exclude_if_clinician_restriction": "clinician_activity_restriction",
}


def evaluate_activity_readiness(
    *,
    activity: dict,
    readiness: ActivityReadiness,
) -> ReadinessDecision:
    values = readiness.model_dump()
    rules = activity.get("eligibility_rules", {})
    missing_fields: list[str] = []

    if any(
        values[field] is True
        for field in (
            "recent_fall",
            "recent_surgery",
            "current_dizziness",
            "current_chest_discomfort",
            "unusual_shortness_of_breath",
            "current_new_or_worsening_pain",
            "clinician_activity_restriction",
        )
    ):
        return ReadinessDecision(
            ReadinessStatus.PROFESSIONAL_REVIEW,
            message=(
                "Given what you shared, I can’t suggest an activity. "
                "Please check with a healthcare professional before starting."
            ),
        )

    if rules.get("requires_independent_walking"):
        ability = values["can_walk_independently"]
        if ability is False:
            return ReadinessDecision(ReadinessStatus.NOT_ELIGIBLE)
        if ability is None:
            missing_fields.append("can_walk_independently")

    for rule, field in EXCLUSION_RULE_FIELDS.items():
        if not rules.get(rule):
            continue
        value = values[field]
        if value is True:
            return ReadinessDecision(
                ReadinessStatus.PROFESSIONAL_REVIEW,
                message=(
                    "Given what you shared, I can’t suggest this "
                    "activity. Please check with a healthcare "
                    "professional before starting."
                ),
            )
        if value is None:
            missing_fields.append(field)

    if missing_fields:
        missing_field = missing_fields[0]
        return ReadinessDecision(
            ReadinessStatus.NEEDS_INFORMATION,
            missing_field=missing_field,
            message=READINESS_QUESTIONS[missing_field],
        )

    return ReadinessDecision(ReadinessStatus.ELIGIBLE)


def activity_request_detected(message: str) -> bool:
    normalized = message.casefold()
    activity_terms = (
        "exercise",
        "activity",
        "walk",
        "walking",
        "stretch",
        "movement",
        "physical activity",
        "breathing",
        "breath exercise",
    )
    request_terms = (
        "suggest",
        "recommend",
        "what can i do",
        "what should i do",
        "give me",
        "help me",
        "want to",
        "would like",
        "can i",
        "could i",
        "any",
    )
    return any(term in normalized for term in activity_terms) and any(
        term in normalized for term in request_terms
    )


def requested_activity_categories(message: str) -> list[str] | None:
    normalized = message.casefold()
    categories = {
        "walking": ("walk", "walking"),
        "seated_mobility": (
            "ankle movement",
            "ankle exercise",
            "shoulder movement",
            "seated movement",
        ),
        "breathing": (
            "breathing",
            "relaxed breath",
            "breath exercise",
            "breathing exercise",
        ),
    }
    selected = [
        category
        for category, terms in categories.items()
        if any(term in normalized for term in terms)
    ]
    return selected or None


def activity_request_cancelled(message: str) -> bool:
    normalized = message.casefold().strip(" .,!?")
    return any(
        phrase in normalized
        for phrase in (
            "not today",
            "not interested",
            "stop asking",
            "forget it",
            "cancel",
            "leave it",
            "i don't want",
            "i do not want",
        )
    )


def parse_readiness_answer(field: str, message: str) -> bool | None:
    normalized = message.casefold().strip(" .,!?")
    negative_starts = (
        "no",
        "nope",
        "not really",
        "i can't",
        "i cannot",
        "can't",
        "cannot",
        "unable",
    )
    affirmative_starts = (
        "yes",
        "yeah",
        "yep",
        "sure",
    )
    if normalized.startswith(negative_starts):
        return False
    if normalized.startswith(affirmative_starts):
        return True
    if field == "can_walk_independently":
        if normalized.startswith(("i can", "i do")):
            return True
        if normalized.startswith(("i cannot", "i can't", "i don’t", "i don't")):
            return False
        if "with my cane" in normalized or "with my walker" in normalized:
            return True
    elif field == "recent_surgery":
        if normalized.startswith("i had surgery") or normalized.startswith(
            "i have had surgery"
        ):
            return True
        if normalized.startswith("i have not had surgery"):
            return False
    elif field == "recent_fall":
        if normalized.startswith("i fell") or normalized.startswith(
            "i have fallen"
        ):
            return True
        if normalized.startswith("i have not fallen"):
            return False
    else:
        positive_prefixes = {
            "current_dizziness": ("i am dizzy", "i feel dizzy"),
            "current_chest_discomfort": (
                "i have chest discomfort",
                "my chest hurts",
            ),
            "unusual_shortness_of_breath": (
                "i am short of breath",
                "i feel short of breath",
            ),
            "current_new_or_worsening_pain": (
                "i have new pain",
                "my pain is worse",
            ),
            "clinician_activity_restriction": (
                "my doctor told me not to",
                "my doctor said not to",
            ),
        }.get(field, ())
        if normalized.startswith(positive_prefixes):
            return True
    return None