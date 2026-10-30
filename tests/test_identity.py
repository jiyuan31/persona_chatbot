import asyncio

from backend.gmmar.identity import (
    Disclosure,
    decide_disclosure,
    strip_ai_self_references,
)
from backend.gmmar.models import (
    ConversationState,
    GMMARStage,
    ResponseDraft,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.orchestrator import GMMAROrchestrator

CHAT = TurnAnalysis(intent=UserIntent.OTHER, concise_reason="test")
GREETING = TurnAnalysis(intent=UserIntent.GREETING, concise_reason="test")
HISTORY = [
    {"role": "user", "text": "Hello"},
    {"role": "model", "text": "Hello! I'm Mei, an AI wellness assistant. What would you like to talk about?"},
]


# --- decision ------------------------------------------------------------------------

def test_disclosure_only_on_first_greeting_or_when_asked():
    fresh = ConversationState()
    greeted = ConversationState(greeted=True)
    assert decide_disclosure(state=fresh, user_message="Hi", recent_history=[]) == Disclosure.FIRST_GREETING
    assert decide_disclosure(state=greeted, user_message="I grew tomatoes", recent_history=HISTORY) == Disclosure.NONE
    # History with an assistant reply counts as greeted even if the state was lost.
    assert decide_disclosure(state=fresh, user_message="I grew tomatoes", recent_history=HISTORY) == Disclosure.NONE
    for asked in [
        "Are you a real person?",
        "am I talking to a human?",
        "What are you, exactly?",
        "You're my only friend.",
        "Do you really care about me?",
    ]:
        assert decide_disclosure(state=greeted, user_message=asked, recent_history=HISTORY) == Disclosure.ASKED, asked


def test_asking_the_assistants_name_lets_it_answer():
    # Seen live: "My name is Rosa." was removed as a repeat introduction and
    # the question went unanswered.
    greeted = ConversationState(greeted=True)
    for asked in [
        "Sorry, what was your name again?",
        "What's your name?",
        "What should I call you?",
        "Who am I talking to?",
        "你叫什么名字？",
    ]:
        assert decide_disclosure(state=greeted, user_message=asked, recent_history=HISTORY) == Disclosure.NAME, asked
    # Asking what it is still gets the full answer.
    assert decide_disclosure(state=greeted, user_message="What's your name, are you a robot?", recent_history=HISTORY) == Disclosure.ASKED
    for ordinary in ["What's your favourite flower?", "My name is Margaret.", "I named my cat Rosa."]:
        assert decide_disclosure(state=greeted, user_message=ordinary, recent_history=HISTORY) == Disclosure.NONE, ordinary


# --- stripping -----------------------------------------------------------------------

def test_strips_repeat_introduction():
    assert strip_ai_self_references("I am Mei, an AI wellness assistant. Tomatoes love sun.") == "Tomatoes love sun."
    assert strip_ai_self_references("Hello! I'm Mei, your AI companion. How was your walk?") == "Hello! How was your walk?"
    assert strip_ai_self_references("My name is Mei and I'm your AI wellness assistant.") is None


def test_strips_as_an_ai_caveats_but_keeps_the_rest():
    assert (
        strip_ai_self_references("As an AI, I do not grow plants, but I can appreciate the joy they bring.")
        == "I can appreciate the joy they bring."
    )
    assert strip_ai_self_references(
        "As an AI, I do not have neighbors or gardens. It sounds like a friendly street."
    ) == "It sounds like a friendly street."
    assert strip_ai_self_references(
        "As an AI, I cannot experience physical pain, but a sore knee can make walks hard."
    ) == "A sore knee can make walks hard."
    assert strip_ai_self_references(
        "While I'm an AI and can't garden, I enjoy hearing about yours."
    ) == "I enjoy hearing about yours."


def test_leaves_ordinary_text_alone():
    text = "I am glad the walk went well.\n\nAs always, rest when you need to."
    assert strip_ai_self_references(text) == text
    assert strip_ai_self_references("Your AI-free afternoon sounds lovely.") == "Your AI-free afternoon sounds lovely."


# --- orchestrator --------------------------------------------------------------------

class FakeAnalyzer:
    def __init__(self, analysis):
        self.analysis = analysis

    async def analyze(self, **_):
        return self.analysis


class FakeStates:
    def __init__(self, state):
        self.state = state

    async def get(self, **_):
        return self.state

    async def save(self, **_):
        pass


class FakeGenerator:
    def __init__(self, draft):
        self.draft = draft
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        return self.draft


def orchestrate(draft, *, state, analysis=CHAT, message="I went to the garden.", history=()):
    generator = FakeGenerator(draft)
    orchestrator = GMMAROrchestrator(
        analyzer=FakeAnalyzer(analysis), generator=generator, state_repository=FakeStates(state)
    )
    result = asyncio.run(
        orchestrator.respond(
            user_id="u",
            conversation_id="c",
            user_message=message,
            persona_instruction="",
            recent_history=list(history),
        )
    )
    return result, generator


def test_repeat_intro_removed_on_later_turns():
    draft = ResponseDraft(
        main_response=(
            "I am Mei, an AI wellness assistant. As an AI, I do not grow plants, "
            "but I can appreciate how calming a garden is."
        )
    )
    result, generator = orchestrate(draft, state=ConversationState(greeted=True), history=HISTORY)
    assert result.message == "I can appreciate how calming a garden is."
    assert "Do not introduce yourself" in generator.calls[0]["mode_instruction"]


def test_intro_kept_on_first_greeting():
    draft = ResponseDraft(main_response="Hello! I am Mei, an AI wellness assistant.", question="How are you today?")
    result, generator = orchestrate(draft, state=ConversationState(), analysis=GREETING, message="Hi")
    assert result.gmmar_stage == GMMARStage.GREETING
    assert "I am Mei, an AI wellness assistant." in result.message
    assert "You may introduce yourself" in generator.calls[0]["mode_instruction"]


def test_ai_disclosure_given_when_user_asks():
    draft = ResponseDraft(main_response="No, I'm an AI wellness assistant, not a real person. I'm glad to keep chatting.")
    result, generator = orchestrate(
        draft, state=ConversationState(greeted=True), message="Are you a real person?", history=HISTORY
    )
    assert "I'm an AI wellness assistant, not a real person." in result.message
    assert "Say plainly and kindly that you are an AI" in generator.calls[0]["mode_instruction"]


def test_reply_that_was_only_an_intro_falls_back():
    draft = ResponseDraft(acknowledgment="I am Mei, an AI wellness assistant.")
    result, _ = orchestrate(draft, state=ConversationState(greeted=True), history=HISTORY)
    assert result.message
    assert "AI" not in result.message
