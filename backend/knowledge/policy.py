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


HEALTH_TOPIC_KEYWORDS = {
    "sleep": {"sleep", "insomnia", "bedtime", "wake up"},
    "nutrition": {"food", "diet", "meal", "recipe", "nutrition"},
    "physical_activity": {"exercise", "walk", "walking", "stretch", "activity"},
    "hydration": {"water", "hydration", "drink enough"},
}


def build_query_plan(*, user_message: str, locale: str) -> KnowledgeQueryPlan:
    normalized = user_message.lower()
    matched_topics: list[str] = []

    for topic, keywords in HEALTH_TOPIC_KEYWORDS.items():
        if any(keyword in normalized for keyword in keywords):
            matched_topics.append(topic)

    if not matched_topics:
        return KnowledgeQueryPlan(need=KnowledgeNeed.NONE, locale=locale)

    return KnowledgeQueryPlan(
        need=KnowledgeNeed.WELLNESS_GUIDANCE,
        search_query=user_message,
        topics=matched_topics[:3],
        locale=locale,
    )
