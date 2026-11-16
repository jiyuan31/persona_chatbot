from enum import Enum

from pydantic import BaseModel, Field, PrivateAttr, field_validator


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


class Subject(str, Enum):
    """Who a user turn is about: the user, the person they care for, or both."""
    SELF = "self"
    CARE_RECIPIENT = "care_recipient"
    BOTH = "both"
    UNCLEAR = "unclear"


class HealthTopic(str, Enum):
    """Approved-knowledge topics; values match ``HEALTH_TOPIC_KEYWORDS``."""
    SLEEP = "sleep"
    NUTRITION = "nutrition"
    PHYSICAL_ACTIVITY = "physical_activity"
    HYDRATION = "hydration"
    CAREGIVING = "caregiving"
    FALLS = "falls"
    SOCIAL_CONNECTION = "social_connection"
    LOCAL_SERVICES = "local_services"
    MEDICATION_SAFETY = "medication_safety"
    BRAIN_HEALTH = "brain_health"


MAXIMUM_HEALTH_TOPICS = 3
# Two lines of the sidebar at the largest text size.
MAXIMUM_TITLE_LENGTH = 40


class TurnAnalysis(BaseModel):
    """Structured classification of one user turn for conversational planning."""
    intent: UserIntent
    affect: Affect = Affect.NEUTRAL

    contains_personal_disclosure: bool = False
    needs_clarification: bool = False
    has_enough_information: bool = True

    explicitly_requests_advice: bool = False
    # The user describes a practical difficulty (stiff knees, poor sleep,
    # boredom) that optional suggestions could help with, without asking for
    # advice. Decides whether to ask permission first (gmmar/policy.py).
    could_use_suggestions: bool = False
    # The user is stuck on a concrete practical problem of their own, of any
    # kind (a phone that will not set up, a form, a symptom, a routine), not
    # only one wellness suggestions could help with. With an upset user and
    # no question allowed, the reply offers help (gmmar/initiative.py).
    has_practical_problem: bool = False
    accepts_previous_advice: bool = False
    rejects_previous_advice: bool = False

    # A basic signal only. A separate safety pipeline should make the
    # final escalation decision.
    possible_safety_concern: bool = False

    # Only set by the analyzer for caregivers; always "self" otherwise.
    subject: Subject = Subject.SELF

    # Which approved-knowledge topics the turn asks about, and a standalone
    # search query for them. Empty when the turn is not a health question.
    health_topics: list[HealthTopic] = Field(default_factory=list)
    knowledge_query: str | None = None
    # The user asks what to do about their own (or the care recipient's)
    # medicines, symptoms or conditions, which general sources cannot settle.
    personal_health_question: bool = False
    # A health or medical question about something no topic above covers
    # (vaccines, hearing, eyesight, teeth, skin, a disease's symptoms, pain).
    # There is no approved source to look up, but a reply stating facts still
    # gets "Not from approved sources" (knowledge/grounding.py).
    other_health_question: bool = False

    # The user says they feel lonely, isolated or cut off from people, or
    # asks about groups, clubs or ways to meet or talk with others. Decide
    # whether the reply offers "Find a group" (backend/community/offer.py).
    feels_lonely: bool = False
    asks_about_groups: bool = False

    # The message states something lasting about the user (or the person
    # they care for) that may be worth remembering. False skips the
    # after-reply memory extraction call; True by default, so a missing
    # field or a failed analysis still runs it (main.py).
    states_lasting_fact: bool = True

    # A short topic for the conversation list ("Knee pain on walks"). Only
    # asked for while the conversation has no title (analyzer.py); None
    # when the turn says too little to name a topic yet.
    conversation_title: str | None = None

    concise_reason: str = Field(
        description=(
            "A short explanation for backend logs. "
            "Do not include private speculation."
        ),
        max_length=200,
    )

    # Trimmed rather than rejected: an over-long list or query should not
    # fail the whole turn analysis.
    @field_validator("health_topics")
    @classmethod
    def _limit_health_topics(cls, value: list[HealthTopic]) -> list[HealthTopic]:
        return list(dict.fromkeys(value))[:MAXIMUM_HEALTH_TOPICS]

    @field_validator("conversation_title")
    @classmethod
    def _tidy_conversation_title(cls, value: str | None) -> str | None:
        value = " ".join((value or "").split()).strip(" .\"'“”")
        if len(value) > MAXIMUM_TITLE_LENGTH:
            # Cut at a word, not mid-word ("Knee pain on wal").
            value = value[:MAXIMUM_TITLE_LENGTH].rsplit(" ", 1)[0]
        return value or None

    @field_validator("knowledge_query")
    @classmethod
    def _limit_knowledge_query(cls, value: str | None) -> str | None:
        value = (value or "").strip()[:300]
        return value or None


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

    # Caregiver mode: turns only about the care recipient since the user's
    # own wellbeing last came up (see gmmar/caregiving.py).
    care_turns_since_check_in: int = 0
    # How many times this conversation has checked on the caregiver (a
    # check-in, or support raised instead); after the first, the next one
    # waits longer (CHECK_IN_REPEAT_AFTER_CARE_TURNS in gmmar/caregiving.py).
    check_ins_this_conversation: int = 0
    # The last reply asked a strained caregiver whether they would like to
    # talk about support or a break (gmmar/caregiving.py); a "yes" next turn
    # leads to Recommend with those suggestions.
    support_offer_pending: bool = False
    # That offer was the general one for low mood, not the caregiver one.
    support_offer_wellbeing: bool = False
    # Support or a break has come up in this conversation, so a turn the
    # safety check flagged as caregiver strain does not mention it again.
    support_mentioned: bool = False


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
    # One short sentence on what the cited sources do not cover; empty when
    # they answer the whole question or no source was used.
    not_covered: str | None = None
    # The model that wrote this draft, set by ResponseGenerator; not part of
    # the schema the model fills in.
    _answered_by: str | None = PrivateAttr(default=None)

    @property
    def answered_by(self) -> str | None:
        return self._answered_by

    # Trimmed rather than rejected, like TurnAnalysis.knowledge_query.
    @field_validator("not_covered")
    @classmethod
    def _limit_not_covered(cls, value: str | None) -> str | None:
        value = (value or "").strip()[:300]
        return value or None


class GMMARResult(BaseModel):
    """Final GMMAR turn result returned to the caller after processing."""
    message: str
    gmmar_stage: GMMARStage
    analysis: TurnAnalysis

    needs_escalation: bool = False
    suggestions: list[Suggestion] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    not_covered: str | None = None
    # Journaling limits the first draft broke ("therapy_technique", …),
    # recorded for evaluation; empty when the reply passed as generated.
    journal_adjustments: list[str] = Field(default_factory=list)
    # What the first draft repeated from recent replies ("repeated_opening",
    # ..., plus "unresolved" if the retry still repeated); see gmmar/repetition.py.
    # [] means checked and fresh; None means the check did not run (safety
    # replies), so repetition rates count only replies that were checked.
    repetition_adjustments: list[str] | None = None
    # Whether a follow-up question was allowed this turn and why
    # ("allowed", "blocked:venting", ...), recorded for evaluation.
    question_policy: str | None = None
    # Caregiver check-in this turn ("question", "statement") when the
    # reply checked on the caregiver themself; None otherwise.
    caregiver_check_in: str | None = None
    # The user's mood this turn, from the analysis (stored for phase 6).
    affect: str | None = None
    # How support was raised with a strained caregiver this turn: "offer"
    # (asked whether they want to talk about it) or "inline" (suggested,
    # because they had asked for advice); None when it was not raised.
    support_form: str | None = None
    # The user said yes to an earlier support offer, so this reply suggests it.
    support_accepted: bool = False
    # The turn analysis failed and a neutral default was used.
    analysis_unavailable: bool = False
    # The model that wrote the reply that was kept (a retry's, if it was
    # kept); None when no model wrote it (the fallback reply). For evaluation.
    answered_by: str | None = None
