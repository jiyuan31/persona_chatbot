from enum import Enum

from pydantic import BaseModel, Field


class GMMARStage(str, Enum):
    """Enumeration of the conversation stages used by the GMMAR strategy."""
    GREETING = "greeting"
    MIRROR = "mirror"
    MATCH = "match"
    ASK = "ask"
    RECOMMEND = "recommend"


class UserIntent(str, Enum):
    """Enumeration of user conversational intents for GMMAR analysis."""
    GREETING = "greeting"
    EMOTIONAL_DISCLOSURE = "emotional_disclosure"
    INFORMATION_REQUEST = "information_request"
    ADVICE_REQUEST = "advice_request"
    ANSWER_TO_QUESTION = "answer_to_question"
    FEEDBACK = "feedback"
    ACCEPTANCE = "acceptance"
    REFUSAL = "refusal"
    OTHER = "other"


class Affect(str, Enum):
    """Enumeration of the primary emotional tones that can be inferred from a user message."""
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    WORRIED = "worried"
    SAD = "sad"
    FRUSTRATED = "frustrated"
    TIRED = "tired"
    ANGRY = "angry"
    UNCERTAIN = "uncertain"


class TurnAnalysis(BaseModel):
    """Structured classification of one user turn for conversational planning."""
    intent: UserIntent
    affect: Affect = Affect.NEUTRAL

    contains_personal_disclosure: bool = False
    needs_clarification: bool = False
    has_enough_information: bool = True

    explicitly_requests_advice: bool = False
    accepts_previous_advice: bool = False
    rejects_previous_advice: bool = False

    # A basic signal only. A separate safety pipeline should make the
    # final escalation decision.
    possible_safety_concern: bool = False

    concise_reason: str = Field(
        description=(
            "A short explanation for backend logs. "
            "Do not include private speculation."
        ),
        max_length=200,
    )


class ConversationState(BaseModel):
    """Persisted state for the current conversation and prior-turn context."""
    greeted: bool = False
    current_stage: GMMARStage = GMMARStage.GREETING

    awaiting_advice_permission: bool = False
    advice_permission_granted: bool = False

    last_recommendation_ids: list[str] = Field(default_factory=list)
    rejected_recommendation_ids: list[str] = Field(default_factory=list)

    activity_readiness: dict[str, bool] = Field(default_factory=dict)
    pending_activity_request: bool = False
    pending_activity_missing_field: str | None = None

    consecutive_unanswered_prompts: int = 0
    turn_count: int = 0


class Suggestion(BaseModel):
    """Optional suggestion returned as part of a response draft."""
    title: str = Field(max_length=100)
    explanation: str = Field(max_length=400)


class ResponseDraft(BaseModel):
    """Model-ready output from the assistant before it is composed into the final message."""
    acknowledgment: str | None = Field(
        default=None,
        max_length=500,
    )
    main_response: str | None = Field(
        default=None,
        max_length=1500,
    )
    question: str | None = Field(
        default=None,
        max_length=300,
    )
    suggestions: list[Suggestion] = Field(
        default_factory=list,
        max_length=5,
    )
    # Ids such as "S1" of approved knowledge sources the draft relied on.
    source_ids: list[str] = Field(
        default_factory=list,
        max_length=6,
    )


class GMMARResult(BaseModel):
    """Final GMMAR turn result returned to the caller after processing."""
    message: str
    gmmar_stage: GMMARStage
    analysis: TurnAnalysis

    needs_escalation: bool = False
    suggestions: list[Suggestion] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    # Journaling limits the first draft broke ("therapy_technique", …),
    # recorded for evaluation; empty when the reply passed as generated.
    journal_adjustments: list[str] = Field(default_factory=list)
    # Whether a follow-up question was allowed this turn and why
    # ("allowed", "blocked:venting", ...), recorded for evaluation.
    question_policy: str | None = None
