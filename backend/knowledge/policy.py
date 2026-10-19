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
    locale: str = "en-SG"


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
}


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    whole_word = keyword.endswith("$")
    stem = re.escape(keyword.rstrip("$"))
    return re.compile(rf"\b{stem}\b" if whole_word else rf"\b{stem}")


_TOPIC_PATTERNS = {
    topic: [_keyword_pattern(keyword) for keyword in keywords]
    for topic, keywords in HEALTH_TOPIC_KEYWORDS.items()
}


def build_query_plan(*, user_message: str, locale: str) -> KnowledgeQueryPlan:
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
