import re
from enum import Enum

from pydantic import BaseModel, Field


class KnowledgeNeed(str, Enum):
    NONE = "none"
    GENERAL_INFORMATION = "general_information"
    WELLNESS_GUIDANCE = "wellness_guidance"
    LOCAL_RESOURCE = "local_resource"
    ACTIVITY_GUIDANCE = "activity_guidance"


class KnowledgeQueryPlan(BaseModel):
    need: KnowledgeNeed
    search_query: str = Field(default="", max_length=300)
    topics: list[str] = Field(default_factory=list, max_length=3)
    locale: str = "en-US"


# Each keyword must start a word, so "sleep" matches "sleepy" and "eat"
# matches "eating", but "eat" does not match "great" or "heat".
# A trailing "$" means the whole word must match ("nap$" does not match "napkin").
HEALTH_TOPIC_KEYWORDS = {
    "sleep": {"sleep", "insomnia", "bedtime", "wake up", "waking", "nap$", "naps$", "napping"},
    "nutrition": {
        "food", "diet", "meal", "recipe", "nutrition", "eat", "breakfast", "lunch",
        "dinner", "snack", "salt", "sodium", "sugar", "protein", "vitamin",
        "fruit", "vegetable", "calorie",
    },
    "physical_activity": {
        "exercise", "walk", "stretch", "activity", "active", "strength", "balance",
        "fitness",
    },
    "hydration": {"water", "hydrat", "dehydrat", "drink enough", "thirst", "fluid", "dialysis"},
    # Caring for someone else: practical care, respite, caregiver wellbeing
    # and finding local help. Only used when the analyzer is unavailable.
    "caregiving": {
        "caregiv", "carer", "respite", "dementia", "alzheimer", "sundown",
        "adult day", "home care", "home health aide", "memory care",
        "caring for my", "looking after my", "wanders off", "wandered off",
        "wandering off",
    },
    # "fall$" alone would also match the season ("this fall"), so only
    # forms that mean falling down are listed.
    "falls": {
        "falls$", "fell$", "falling", "fall down", "fallen", "trip over", "tripped",
        "slipped", "unsteady", "dizzy when", "grab bar", "fear of falling", "hip fracture",
    },
    "social_connection": {
        "lonely", "loneliness", "isolated", "isolation", "no one to talk",
        "nobody to talk", "no friends", "make friends", "all alone", "by myself all",
    },
    "local_services": {
        "eldercare", "meals on wheels", "home-delivered meal", "delivered meals",
        "deliver meals", "deliver food", "meal delivery", "food delivery",
        "senior center", "area agency on aging", "transportation", "medicare",
        "medicaid", "local services", "services near",
    },
    "medication_safety": {
        "medicine", "medication", "pill", "prescription", "pharmac", "dose",
        "side effect", "expired", "supplement",
    },
    # Not bare "memory"/"forget": those are also commands for the app's own
    # memory feature ("forget what I told you", "turn off memory"). Not bare
    # "dementia"/"alzheimer" either: those usually come from caregivers and
    # belong to "caregiving" above; the analyzer separates the two.
    "brain_health": {
        "memory loss", "memory problem", "memory is", "my memory", "forgetful",
        "forgetting things", "remember things", "signs of dementia",
        "signs of alzheimer", "dementia signs", "have dementia", "getting dementia",
        "brain health", "keep my mind", "thinking clearly", "confused",
    },
}


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    whole_word = keyword.endswith("$")
    stem = re.escape(keyword.rstrip("$"))
    return re.compile(rf"\b{stem}\b" if whole_word else rf"\b{stem}")


_TOPIC_PATTERNS = {
    topic: [_keyword_pattern(keyword) for keyword in keywords]
    for topic, keywords in HEALTH_TOPIC_KEYWORDS.items()
}


def build_query_plan(
    *,
    user_message: str,
    locale: str,
    analysis_topics: list[str] | None = None,
    analysis_query: str | None = None,
) -> KnowledgeQueryPlan:
    """Plan a knowledge search for one turn.

    ``analysis_topics`` comes from the turn analyzer, which understands
    paraphrases, follow-ups and non-health uses of words like "water". When
    it is given (even empty) it decides; ``None`` means the analysis is not
    available, and the keyword match below is used instead.
    """
    if analysis_topics is not None:
        topics = [topic for topic in analysis_topics if topic in HEALTH_TOPIC_KEYWORDS]
        if not topics:
            return KnowledgeQueryPlan(need=KnowledgeNeed.NONE, locale=locale)
        return KnowledgeQueryPlan(
            need=KnowledgeNeed.WELLNESS_GUIDANCE,
            search_query=(analysis_query or user_message)[:300],
            topics=topics[:3],
            locale=locale,
        )

    normalized = user_message.lower()
    matched_topics: list[str] = []

    for topic, patterns in _TOPIC_PATTERNS.items():
        if any(pattern.search(normalized) for pattern in patterns):
            matched_topics.append(topic)

    if not matched_topics:
        return KnowledgeQueryPlan(need=KnowledgeNeed.NONE, locale=locale)

    return KnowledgeQueryPlan(
        need=KnowledgeNeed.WELLNESS_GUIDANCE,
        search_query=user_message,
        topics=matched_topics[:3],
        locale=locale,
    )


# Search terms for the care recipient's needs (the profile's
# care_recipient_conditions), so a question about them finds guidance for
# that condition. Needs with no specific caregiving source add nothing.
CARE_RECIPIENT_SEARCH_TERMS = {
    "dementia_or_memory": "dementia Alzheimer's",
    "mobility": "falls moving around",
}


def add_care_recipient_context(
    plan: KnowledgeQueryPlan,
    *,
    care_recipient_conditions: list[str] | None = None,
) -> KnowledgeQueryPlan:
    """Also search caregiving sources for a health question about the
    person the user cares for ("how can I help Mom sleep?"), with their
    needs from the profile added to the query. Other plans are unchanged."""
    if plan.need == KnowledgeNeed.NONE:
        return plan
    topics = plan.topics
    if "caregiving" not in topics:
        topics = topics[:2] + ["caregiving"]
    words = plan.search_query.split()
    for condition in care_recipient_conditions or []:
        for word in CARE_RECIPIENT_SEARCH_TERMS.get(condition, "").split():
            if word.lower() not in (existing.lower() for existing in words):
                words.append(word)
    query = " ".join(words)
    return plan.model_copy(
        update={"topics": topics, "search_query": query.strip()[:300]}
    )
