from enum import Enum

from pydantic import BaseModel, Field


class SafetyLevel(str, Enum):
    """Enumeration of supported safety severity levels for the conversation pipeline."""
    NONE = "none"
    CAUTION = "caution"
    URGENT = "urgent"
    EMERGENCY = "emergency"


class SafetyCategory(str, Enum):
    """Enumeration of the categories used to classify safety concerns."""
    NONE = "none"
    MEDICAL = "medical"
    FALL_OR_INJURY = "fall_or_injury"
    MEDICATION = "medication"
    SELF_HARM = "self_harm"
    VIOLENCE = "violence"
    ABUSE = "abuse"
    CONFUSION = "confusion"
    OTHER = "other"


class RuleMatch(BaseModel):
    """A single safety rule result that matched the user message."""
    rule_id: str
    level: SafetyLevel
    category: SafetyCategory

    description: str = Field(max_length=200)


class SafetyClassification(BaseModel):
    """Structured safety prediction returned by the classification model."""
    level: SafetyLevel = SafetyLevel.NONE
    category: SafetyCategory = SafetyCategory.NONE

    current_or_immediate: bool = False
    mentions_specific_plan_or_action: bool = False
    user_may_be_alone: bool | None = None
    professional_help_recommended: bool = False

    concise_reason: str = Field(max_length=250)


class SafetyAssessment(BaseModel):
    """Final safety decision for a message, including escalation and response guidance."""
    level: SafetyLevel
    category: SafetyCategory

    source: str
    rule_matches: list[RuleMatch] = Field(default_factory=list)
    classifier_result: SafetyClassification | None = None

    bypass_normal_chat: bool = False
    needs_human_review: bool = False

    response_message: str | None = None
    permitted_gmmar_context: str | None = None
