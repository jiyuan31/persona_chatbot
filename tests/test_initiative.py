import asyncio

from backend.gmmar.initiative import (
    PAUSE_REPLIES,
    PAUSE_REPLY,
    FollowUpFrequency,
    Interaction,
    decide_question_policy,
    is_pause_phrase,
    is_pause_request,
    is_reply_button_text,
    limit_questions,
    stage_without_question,
    wants_no_questions,
)
from backend.gmmar.models import (
    Affect,
    ConversationState,
    GMMARStage,
    ResponseDraft,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.orchestrator import GMMAROrchestrator
from backend.persona.validation import validate_persona_values
from backend.safety import SAFETY_RESOURCES_BY_REGION, SafetyLevel, SafetyService
from backend.schemas import ChatRequest, ChatResponse
from test_conversation_api import _setup, _teardown

CHAT = TurnAnalysis(intent=UserIntent.OTHER, concise_reason="test")
UNCLEAR = TurnAnalysis(intent=UserIntent.OTHER, needs_clarification=True, concise_reason="test")
SAD = TurnAnalysis(intent=UserIntent.EMOTIONAL_DISCLOSURE, affect=Affect.SAD, concise_reason="test")

ASKED = {"role": "model", "text": "That sounds lovely. What did you plant?"}
TOLD = {"role": "model", "text": "That sounds lovely."}
USER = {"role": "user", "text": "I went to the garden."}


def policy(frequency, history, *, analysis=CHAT, stage=GMMARStage.MATCH, message="I went out today.", interaction=None):
    return decide_question_policy(
        frequency=frequency,
        analysis=analysis,
        stage=stage,
        user_message=message,
        recent_history=history,
        interaction=interaction,
    )


# --- the setting ---------------------------------------------------------------

def test_follow_up_frequency_is_a_persona_choice_with_a_default():
    # Personas saved before this setting existed get the default.
    assert validate_persona_values({}, reject_unknown_fields=False)["follow_up_frequency"] == "sometimes"
    assert validate_persona_values({"follow_up_frequency": "often"})["follow_up_frequency"] == "often"


# --- when a question is allowed --------------------------------------------------

def test_sometimes_does_not_ask_after_every_reply():
    assert policy(FollowUpFrequency.SOMETIMES, []).allowed
    assert policy(FollowUpFrequency.SOMETIMES, [USER, TOLD, USER, TOLD]).allowed
    # A question in either of the last two replies holds the next one back.
    assert not policy(FollowUpFrequency.SOMETIMES, [USER, ASKED]).allowed
    assert policy(FollowUpFrequency.SOMETIMES, [USER, ASKED, USER, TOLD]).reason == "blocked:recent_question"


def test_often_allows_more_but_never_three_in_a_row():
    assert policy(FollowUpFrequency.OFTEN, [USER, ASKED]).allowed
    assert not policy(FollowUpFrequency.OFTEN, [USER, ASKED, USER, ASKED]).allowed


def test_only_when_needed_asks_only_to_clarify():
    assert not policy(FollowUpFrequency.ONLY_WHEN_NEEDED, []).allowed
    assert policy(FollowUpFrequency.ONLY_WHEN_NEEDED, [], analysis=UNCLEAR).allowed
    # A needed clarification is not held back by a recent question.
    assert policy(FollowUpFrequency.SOMETIMES, [USER, ASKED], analysis=UNCLEAR).allowed


def test_venting_and_refusals_block_every_question():
    for message in [
        "I just want to vent",
        "I just need to vent about my day",
        "Please don't ask me questions",
        "Not now",
        "Stop",
        "No thanks",
        "I don’t want to talk about it",  # curly apostrophe
    ]:
        result = policy(FollowUpFrequency.OFTEN, [], analysis=UNCLEAR, message=message)
        assert not result.allowed, message
        assert result.reason in {"blocked:venting", "blocked:refusal"}
    # The analyzer's refusal counts too.
    refusal = TurnAnalysis(intent=UserIntent.REFUSAL, concise_reason="test")
    assert policy(FollowUpFrequency.OFTEN, [], analysis=refusal).reason == "blocked:refusal"


def test_ordinary_answers_are_not_refusals():
    assert wants_no_questions("No") is None  # "Did you sleep well?" "No"
    assert wants_no_questions("I just want to talk") is None
    assert wants_no_questions("I stopped by the shop") is None


def test_a_bare_agreement_may_get_a_question_even_after_one():
    # Seen live: "I agree" got "Agreement makes planning so much easier." and
    # nothing to go on from.
    recent = [USER, ASKED, USER, TOLD]
    for message in ["I agree", "I agree.", "So true!", "Me too", "That's right", "Exactly", "I totally agree with you"]:
        assert policy(FollowUpFrequency.SOMETIMES, recent, message=message).reason == "allowed:agreement", message
    # More than agreement is decided as usual; "Only when needed" still holds.
    assert policy(FollowUpFrequency.SOMETIMES, recent, message="I agree, the trees were lovely").reason == "blocked:recent_question"
    assert not policy(FollowUpFrequency.ONLY_WHEN_NEEDED, recent, message="I agree").allowed


def test_reply_controls():
    assert policy(FollowUpFrequency.ONLY_WHEN_NEEDED, [USER, ASKED], interaction=Interaction.KEEP_TALKING).allowed
    assert policy(FollowUpFrequency.OFTEN, [], interaction=Interaction.PAUSE).reason == "blocked:pause"
    assert is_pause_request("Pause here", None)
    assert is_pause_request("anything", Interaction.PAUSE)
    assert not is_pause_request("Can we pause the music?", None)


def test_the_ask_stage_becomes_a_stage_that_does_not_ask():
    assert stage_without_question(GMMARStage.ASK, SAD) == GMMARStage.MIRROR
    assert stage_without_question(GMMARStage.ASK, CHAT) == GMMARStage.MATCH
    assert stage_without_question(GMMARStage.RECOMMEND, CHAT) == GMMARStage.RECOMMEND


# --- enforcement on the draft ------------------------------------------------------

def test_limit_questions_removes_every_question_when_blocked():
    draft = ResponseDraft(
        acknowledgment="That sounds hard. Are you okay?",
        main_response="Rest helps. Do you rest enough?",
        question="Want to tell me more?",
    )
    limited = limit_questions(draft, allowed=False)
    assert limited.question is None
    assert limited.acknowledgment == "That sounds hard."
    assert limited.main_response == "Rest helps."


def test_limit_questions_keeps_exactly_one():
    with_field = limit_questions(
        ResponseDraft(main_response="Nice. Was it sunny?", question="What did you plant? Roses?"),
        allowed=True,
    )
    assert with_field.question == "What did you plant?"
    assert with_field.main_response == "Nice."
    in_body = limit_questions(ResponseDraft(main_response="Nice. Was it sunny? Did you go far?"), allowed=True)
    assert in_body.main_response == "Nice. Did you go far?"


# --- orchestrator --------------------------------------------------------------------

class FakeAnalyzer:
    def __init__(self, analysis):
        self.analysis = analysis

    async def analyze(self, **_):
        return self.analysis


class FakeStates:
    async def get(self, **_):
        return ConversationState(greeted=True, advice_permission_granted=True)

    async def save(self, **_):
        pass


class FakeGenerator:
    def __init__(self, draft):
        self.draft = draft
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        return self.draft


def orchestrate(draft, *, analysis=CHAT, message="I went to the garden.", history=(), **kwargs):
    generator = FakeGenerator(draft)
    orchestrator = GMMAROrchestrator(analyzer=FakeAnalyzer(analysis), generator=generator, state_repository=FakeStates())
    result = asyncio.run(
        orchestrator.respond(
            user_id="u",
            conversation_id="c",
            user_message=message,
            persona_instruction="",
            recent_history=list(history),
            **kwargs,
        )
    )
    return result, generator


def test_orchestrator_tells_the_model_and_strips_a_question_it_should_not_ask():
    draft = ResponseDraft(acknowledgment="I hear you.", main_response="Days like that are tiring.", question="What happened?")
    result, generator = orchestrate(draft, analysis=SAD, message="I just want to vent")
    assert "Do NOT ask any question" in generator.calls[0]["mode_instruction"]
    assert "?" not in result.message
    assert result.question_policy == "blocked:venting"


def test_orchestrator_allows_one_question_when_permitted():
    draft = ResponseDraft(main_response="Gardens are calming.", question="What did you plant? And when?")
    result, generator = orchestrate(draft, follow_up_frequency=FollowUpFrequency.OFTEN)
    assert "You MAY ask one follow-up question" in generator.calls[0]["mode_instruction"]
    assert result.message.count("?") == 1
    assert result.question_policy == "allowed"


def test_give_advice_recommends():
    draft = ResponseDraft(main_response="Here are some ideas.", suggestions=[{"title": "Walk", "explanation": "A short walk."}])
    result, _ = orchestrate(draft, interaction=Interaction.SUGGESTIONS, message="Give advice")
    assert result.gmmar_stage == GMMARStage.RECOMMEND
    assert "**Walk**" in result.message


# --- API: "Pause here" -----------------------------------------------------------------

def test_pause_here_gets_a_fixed_reply_without_a_model_call(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            raise AssertionError("pausing must not call the model")

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main, "safety_service", None)
        try:
            created = (await client.post("/conversations", json={})).json()
            async with sessions() as session:
                result: ChatResponse = await main.chat(
                    ChatRequest(conversation_id=created["id"], message="Pause here", interaction="pause"),
                    user_id="user-a",
                    session=session,
                )
            assert result.message == PAUSE_REPLY
            assert "?" not in result.message
            assert result.question_policy == "blocked:pause"
            detail = (await client.get(f"/conversations/{created['id']}")).json()
            assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
            assert detail["messages"][-1]["metadata"]["interaction"] == "pause"
            # The press itself is marked too, so it is not offered for editing.
            assert detail["messages"][0]["metadata"]["interaction"] == "pause"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


# --- "Pause here" skips the AI safety check, not the keyword rules ----------------------

class RecordingClassifier:
    def __init__(self):
        self.messages = []

    async def classify(self, *, user_message, recent_history):
        self.messages.append(user_message)
        raise RuntimeError("model unavailable in tests")


def safety_service(classifier):
    return SafetyService(classifier=classifier, resources=SAFETY_RESOURCES_BY_REGION["default"])


def test_pause_phrase_is_only_the_whole_message():
    assert is_pause_phrase("Pause here")
    assert is_pause_phrase("  let's pause. ")
    assert not is_pause_phrase("Pause here, I can't breathe")
    assert not is_pause_phrase("Can we pause the music?")


def test_safety_check_without_classifier_still_runs_keyword_rules():
    classifier = RecordingClassifier()
    service = safety_service(classifier)
    calm = asyncio.run(service.assess(user_message="Pause here", recent_history=[], use_classifier=False))
    assert calm.level == SafetyLevel.NONE
    urgent = asyncio.run(service.assess(user_message="I can't breathe", recent_history=[], use_classifier=False))
    assert urgent.level != SafetyLevel.NONE
    assert classifier.messages == []


def test_pause_button_skips_the_classifier_but_other_text_does_not(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        classifier = RecordingClassifier()
        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main, "safety_service", safety_service(classifier))
        try:
            created = (await client.post("/conversations", json={})).json()
            async with sessions() as session:
                result = await main.chat(
                    ChatRequest(conversation_id=created["id"], message="Pause here", interaction="pause"),
                    user_id="user-a",
                    session=session,
                )
            assert result.message == PAUSE_REPLY
            assert classifier.messages == []

            # Other text sent with the pause flag is still classified.
            async with sessions() as session:
                result = await main.chat(
                    ChatRequest(conversation_id=created["id"], message="I feel awful today", interaction="pause"),
                    user_id="user-a",
                    session=session,
                )
            # A second pause in the same conversation gets a different wording.
            assert result.message in PAUSE_REPLIES and result.message != PAUSE_REPLY
            assert "?" not in result.message
            assert classifier.messages == ["I feel awful today"]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


# --- Reply buttons skip the AI safety check too -------------------------------------------

def test_reply_button_text_is_only_the_label_with_the_flag():
    assert is_reply_button_text("Keep talking", Interaction.KEEP_TALKING)
    assert is_reply_button_text("Give advice", Interaction.SUGGESTIONS)
    assert is_reply_button_text("Keep reflecting", Interaction.KEEP_TALKING)
    # Information and planning conversations word the same requests their own way.
    assert is_reply_button_text("Tell me more", Interaction.KEEP_TALKING)
    assert is_reply_button_text("Keep planning", Interaction.KEEP_TALKING)
    assert is_reply_button_text("Suggest a step", Interaction.SUGGESTIONS)
    # Typed text, or other text sent with the flag, is a normal message.
    assert not is_reply_button_text("Keep talking", None)
    assert not is_reply_button_text("Give advice, I fell and can't get up", Interaction.SUGGESTIONS)


def test_reply_button_skips_the_classifier_but_other_text_does_not(monkeypatch):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            if kwargs.get("early_analysis") is not None:
                await kwargs["early_analysis"]
            return ChatResponse(message="A reply.")

        async def analyze_turn(**kwargs):
            return CHAT

        classifier = RecordingClassifier()
        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main, "safety_service", safety_service(classifier))
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze_turn)
        try:
            created = (await client.post("/conversations", json={})).json()
            for message, interaction in (
                ("Keep talking", "keep_talking"),
                ("Give advice", "suggestions"),
                ("I feel awful today", "keep_talking"),
            ):
                async with sessions() as session:
                    await main.chat(
                        ChatRequest(conversation_id=created["id"], message=message, interaction=interaction),
                        user_id="user-a",
                        session=session,
                    )
            assert classifier.messages == ["I feel awful today"]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
