"""Reply-quality fixes found by the live GMMAR scenario run.

1. The opening greeting's question does not count as a recent question.
2. A reply does not repeat itself across its parts.
3. "Keep talking" continues the conversation instead of asking to advise.
"""
import asyncio
import json

from backend.gmmar.initiative import (
    FollowUpFrequency,
    Interaction,
    decide_question_policy,
    recent_assistant_questions,
)
from backend.gmmar.models import (
    ConversationState,
    GMMARStage,
    ResponseDraft,
    Suggestion,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.orchestrator import GMMAROrchestrator
from backend.gmmar.repetition import REPEATED_WITHIN_REPLY, remove_repeats_within_reply
from backend.gmmar.state_repository import ConversationStateRepository
from backend.gmmar.streaming import SentenceStream

GREETING = {"role": "model", "text": "Hello. I'm Mei. What's on your mind today?"}
KNEE_CARDS = [
    Suggestion(title="Seated leg extensions", explanation="Gently straighten and bend your leg while sitting on the bed."),
    Suggestion(title="Ankle pumps", explanation="Point and flex your feet to encourage circulation."),
    Suggestion(title="Heel slides", explanation="Slide your heel slowly toward you and back out."),
]


# --- 1. the opening greeting ------------------------------------------------


def test_opening_greeting_is_not_a_recent_question():
    history = [GREETING, {"role": "user", "text": "How much water should I drink?"}]
    assert recent_assistant_questions(history, window=2) == 0


def test_first_answer_after_the_greeting_may_ask_a_follow_up():
    policy = decide_question_policy(
        frequency=FollowUpFrequency.SOMETIMES,
        analysis=TurnAnalysis(intent=UserIntent.INFORMATION_REQUEST, concise_reason="test"),
        stage=GMMARStage.MATCH,
        user_message="How much water should I drink?",
        recent_history=[GREETING],
    )
    assert policy.allowed and policy.reason == "allowed"


def test_real_replies_with_questions_still_count():
    history = [
        GREETING,
        {"role": "user", "text": "I planted tomatoes."},
        {"role": "model", "text": "Lovely. What variety did you pick?"},
        {"role": "user", "text": "Cherry ones."},
    ]
    assert recent_assistant_questions(history, window=2) == 1


# --- 2. repeats within one reply --------------------------------------------


def test_second_greeting_is_removed():
    draft = ResponseDraft(
        acknowledgment="Good morning.",
        main_response="Hello, and good morning. I'm glad you stopped by.",
    )
    cleaned, removed = remove_repeats_within_reply(draft, stage=GMMARStage.GREETING)
    assert removed
    assert cleaned.main_response == "I'm glad you stopped by."


def test_near_copied_sentence_is_removed():
    draft = ResponseDraft(
        acknowledgment="Morning stiffness in the knees is very common for many people.",
        main_response="Morning stiffness in the knees is very common for lots of people. Warmth can help.",
    )
    cleaned, removed = remove_repeats_within_reply(draft, stage=GMMARStage.MATCH)
    assert removed
    assert cleaned.main_response == "Warmth can help."


def test_recommend_prose_that_lists_the_cards_is_removed():
    draft = ResponseDraft(
        acknowledgment="You could try a few gentle movements before getting up.",
        main_response=(
            "One option is slow seated leg extensions. Another choice is ankle pumps to increase blood flow.\n"
            "If the stiffness lasts or gets worse, please talk to your doctor."
        ),
        suggestions=KNEE_CARDS,
    )
    cleaned, removed = remove_repeats_within_reply(draft, stage=GMMARStage.RECOMMEND)
    assert removed
    # The precaution stays.
    assert cleaned.main_response == "If the stiffness lasts or gets worse, please talk to your doctor."


def test_precautions_and_introductions_are_kept_even_when_they_name_a_card():
    draft = ResponseDraft(
        acknowledgment="Here are a few gentle ideas.",
        main_response="Stop the leg extensions if your knee hurts.",
        suggestions=KNEE_CARDS,
    )
    cleaned, removed = remove_repeats_within_reply(draft, stage=GMMARStage.RECOMMEND)
    assert not removed
    assert cleaned == draft


def test_cards_are_only_compared_in_recommend():
    draft = ResponseDraft(acknowledgment="Thanks.", main_response="Ankle pumps help circulation a lot.")
    _, removed = remove_repeats_within_reply(draft, stage=GMMARStage.MATCH)
    assert not removed


def _stream(draft: dict, **options) -> str:
    sent: list[str] = []

    async def emit(delta):
        sent.append(delta)

    stream = SentenceStream(emit=emit, strip_identity=True, questions_allowed=False, **options)
    text = json.dumps(draft)

    async def run():
        for end in range(1, len(text) + 1):
            await stream.feed(text[:end])

    asyncio.run(run())
    return "".join(sent)


def test_streaming_skips_a_repeated_greeting():
    streamed = _stream(
        {"acknowledgment": "Good morning. It's lovely to hear from you.", "main_response": "Hello, and good morning. Water helps."}
    )
    assert streamed == "Good morning. It's lovely to hear from you.\n\nWater helps."


def test_streaming_keeps_the_greeting_the_final_reply_keeps():
    # A lone "Good morning." acknowledgment is dropped from the final reply,
    # so the main response's greeting is the only one and stays.
    streamed = _stream({"acknowledgment": "Good morning.", "main_response": "Hello, and good morning. Water helps."})
    assert streamed == "Hello, and good morning. Water helps."


def test_streaming_holds_the_main_response_in_recommend():
    streamed = _stream(
        {"acknowledgment": "Here are some ideas.", "main_response": "Ankle pumps help."},
        stream_main_response=False,
    )
    assert streamed == "Here are some ideas."


class FixedAnalyzer:
    def __init__(self, analysis):
        self.analysis = analysis

    async def analyze(self, **_kwargs):
        return self.analysis


class RecordingGenerator:
    def __init__(self, draft):
        self.draft = draft
        self.stages = []

    async def generate(self, **kwargs):
        self.stages.append(kwargs["stage"])
        return self.draft


def _respond(analysis, draft, *, interaction=None, history=None, state=None):
    generator = RecordingGenerator(draft)
    repository = ConversationStateRepository()
    orchestrator = GMMAROrchestrator(analyzer=FixedAnalyzer(analysis), generator=generator, state_repository=repository)

    async def run():
        await repository.save(user_id="u", conversation_id="c", state=state or ConversationState(greeted=True))
        return await orchestrator.respond(
            user_id="u",
            conversation_id="c",
            user_message="Keep talking" if interaction else "Tell me more.",
            persona_instruction="",
            recent_history=history or [GREETING],
            interaction=interaction,
        )

    return asyncio.run(run()), generator


def test_orchestrator_records_a_reply_that_repeated_itself():
    result, _ = _respond(
        TurnAnalysis(intent=UserIntent.INFORMATION_REQUEST, concise_reason="test"),
        ResponseDraft(
            acknowledgment="Good morning. It's lovely to hear from you.",
            main_response="Hello, and good morning. Water helps.",
        ),
    )
    assert REPEATED_WITHIN_REPLY in result.repetition_adjustments
    assert result.message == "Good morning. It's lovely to hear from you.\n\nWater helps."


# --- 3. Keep talking --------------------------------------------------------


GARDEN = [
    GREETING,
    {"role": "user", "text": "I planted tomatoes and basil this week."},
    {"role": "model", "text": "That sounds like a lovely start to the season."},
]


def test_keep_talking_continues_instead_of_asking_to_advise():
    # intent=other without advice permission is what the policy answers with Ask.
    result, generator = _respond(
        TurnAnalysis(intent=UserIntent.OTHER, concise_reason="test"),
        ResponseDraft(main_response="Basil and tomatoes grow well side by side.", question="Which did you plant first?"),
        interaction=Interaction.KEEP_TALKING,
        history=GARDEN,
    )
    assert generator.stages == [GMMARStage.MATCH]
    assert result.gmmar_stage == GMMARStage.MATCH
    assert result.question_policy == "allowed:keep_talking"
    assert result.message.endswith("Which did you plant first?")


def test_keep_talking_still_asks_when_a_clarification_is_needed():
    _, generator = _respond(
        TurnAnalysis(intent=UserIntent.OTHER, needs_clarification=True, concise_reason="test"),
        ResponseDraft(main_response="Happy to keep going.", question="What would you like to talk about?"),
        interaction=Interaction.KEEP_TALKING,
        history=GARDEN,
    )
    assert generator.stages == [GMMARStage.ASK]


def test_small_talk_is_matched_without_offering_advice():
    _, generator = _respond(
        TurnAnalysis(intent=UserIntent.OTHER, concise_reason="test"),
        ResponseDraft(main_response="Basil and tomatoes grow well side by side."),
        history=GARDEN,
    )
    assert generator.stages == [GMMARStage.MATCH]
