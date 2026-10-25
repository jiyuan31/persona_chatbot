import asyncio

from backend.gmmar.initiative import PAUSE_REPLIES
from backend.gmmar.models import (
    Affect,
    ConversationState,
    GMMARStage,
    ResponseDraft,
    Suggestion,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.orchestrator import GMMAROrchestrator
from backend.gmmar.repetition import (
    REPEATED_OPENING,
    REPEATED_SENTENCE,
    REPEATED_SUGGESTION,
    UNRESOLVED,
    find_repetition,
    pick_unused,
    repetition_instruction,
)
from backend.gmmar.session_modes import SessionType
from backend.gmmar.validator import FALLBACK_ACKNOWLEDGMENTS, create_fallback_draft

DISCLOSURE = TurnAnalysis(intent=UserIntent.EMOTIONAL_DISCLOSURE, affect=Affect.TIRED, concise_reason="test")

EARLIER = "That sounds like a really long day. Caring for someone every day can be exhausting for anyone."


def _history(*replies):
    turns = []
    for reply in replies:
        turns.append({"role": "user", "text": "Another tiring day."})
        turns.append({"role": "model", "text": reply})
    return turns


# --- detection ---------------------------------------------------------------

def test_no_history_means_no_repetition():
    assert not find_repetition(EARLIER, recent_history=[])


def test_detects_a_repeated_opening():
    report = find_repetition("That sounds like a really hard week.", recent_history=_history(EARLIER))
    assert REPEATED_OPENING in report.problems


def test_detects_a_near_identical_sentence():
    report = find_repetition(
        "I hear you. Caring for someone every single day can be exhausting for anyone.",
        recent_history=_history(EARLIER),
    )
    assert report.problems == [REPEATED_SENTENCE]
    assert "Caring for someone every single day can be exhausting for anyone." in report.repeated


def test_short_generic_sentences_are_not_flagged():
    report = find_repetition("Thank you. I see.", recent_history=_history("Thank you. I see."))
    assert REPEATED_SENTENCE not in report.problems


def test_detects_a_repeated_suggestion_title():
    earlier = "Here is one idea.\n\n**Take a short walk**\nA few minutes outside can help."
    report = find_repetition(
        "Another option.",
        recent_history=_history(earlier),
        suggestion_titles=["Take a short walk"],
    )
    assert REPEATED_SUGGESTION in report.problems


def test_a_fresh_reply_passes():
    assert not find_repetition(
        "Looking after your mother on top of work is a lot to carry.",
        recent_history=_history(EARLIER),
    )


def test_only_recent_replies_are_compared():
    old = _history(EARLIER) + _history(*[f"Reply number {n} about something else entirely." for n in range(5)])
    assert not find_repetition(EARLIER, recent_history=old)


# --- "already said" instruction ------------------------------------------------

def test_instruction_lists_openings_questions_and_suggestions():
    earlier = "That sounds hard. How did you sleep last night?\n\n**Take a short walk**\nIt can help."
    instruction = repetition_instruction(_history(earlier))
    assert instruction.startswith("VARIETY")
    assert '"How did you sleep last night?"' in instruction
    assert '"Take a short walk"' in instruction


def test_instruction_is_empty_without_earlier_replies():
    assert repetition_instruction([]) == ""
    assert repetition_instruction([{"role": "user", "text": "Hi"}]) == ""


# --- rotating fixed texts ------------------------------------------------------

def test_pick_unused_prefers_unseen_then_least_recent():
    options = ("A first.", "B second.", "C third.")
    assert pick_unused(options, []) == "A first."
    assert pick_unused(options, _history("A first.")) == "B second."
    assert pick_unused(options, _history("A first.", "B second.", "C third.")) == "A first."


def test_fallback_drafts_rotate():
    first = create_fallback_draft(GMMARStage.MIRROR)
    assert first.acknowledgment == FALLBACK_ACKNOWLEDGMENTS[0]
    second = create_fallback_draft(GMMARStage.MIRROR, _history(first.acknowledgment))
    assert second.acknowledgment != first.acknowledgment


def test_pause_replies_never_ask_a_question():
    assert all("?" not in reply for reply in PAUSE_REPLIES)


# --- orchestrator: one retry ---------------------------------------------------

class FakeAnalyzer:
    async def analyze(self, **_):
        return DISCLOSURE


class FakeStates:
    async def get(self, **_):
        return ConversationState(greeted=True)

    async def save(self, **_):
        pass


class FakeGenerator:
    def __init__(self, drafts):
        self.drafts = list(drafts)
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        return self.drafts.pop(0)


def _respond(drafts, history, session_type=SessionType.TALK):
    generator = FakeGenerator(drafts)
    orchestrator = GMMAROrchestrator(analyzer=FakeAnalyzer(), generator=generator, state_repository=FakeStates())
    result = asyncio.run(
        orchestrator.respond(
            user_id="u",
            conversation_id="c",
            user_message="Another long day with my mother.",
            persona_instruction="",
            recent_history=history,
            session_type=session_type,
        )
    )
    return result, generator


def test_fresh_reply_makes_one_model_call_and_gets_the_variety_rule():
    result, generator = _respond(
        [ResponseDraft(acknowledgment="Looking after your mother on top of work is a lot to carry.")],
        _history(EARLIER),
    )
    assert len(generator.calls) == 1
    assert "VARIETY" in generator.calls[0]["mode_instruction"]
    assert result.repetition_adjustments == []


def test_repeated_reply_is_regenerated_once_and_recorded():
    result, generator = _respond(
        [
            ResponseDraft(acknowledgment=EARLIER),
            ResponseDraft(acknowledgment="Looking after your mother on top of work is a lot to carry."),
        ],
        _history(EARLIER),
    )
    assert len(generator.calls) == 2
    assert "REPEATED EARLIER REPLIES" in generator.calls[1]["mode_instruction"]
    assert result.message == "Looking after your mother on top of work is a lot to carry."
    assert REPEATED_OPENING in result.repetition_adjustments
    assert UNRESOLVED not in result.repetition_adjustments


def test_retry_that_still_repeats_keeps_the_first_reply_and_is_marked_unresolved():
    result, generator = _respond(
        [ResponseDraft(acknowledgment=EARLIER), ResponseDraft(acknowledgment=EARLIER)],
        _history(EARLIER),
    )
    assert len(generator.calls) == 2
    assert result.message == EARLIER
    assert result.repetition_adjustments[-1] == UNRESOLVED


def test_repeated_suggestion_triggers_a_retry():
    earlier = "Here is one idea.\n\n**Take a short walk**\nA few minutes outside can help."
    walk = Suggestion(title="Take a short walk", explanation="A little fresh air may help.")
    stretch = Suggestion(title="Stretch for a minute", explanation="Gentle stretching may feel good.")
    analysis_free = [
        ResponseDraft(main_response="One option, if you like.", suggestions=[walk]),
        ResponseDraft(main_response="Another option, if you like.", suggestions=[stretch]),
    ]
    generator = FakeGenerator(analysis_free)

    class AdviceAnalyzer:
        async def analyze(self, **_):
            return TurnAnalysis(intent=UserIntent.ADVICE_REQUEST, explicitly_requests_advice=True, concise_reason="t")

    orchestrator = GMMAROrchestrator(analyzer=AdviceAnalyzer(), generator=generator, state_repository=FakeStates())
    result = asyncio.run(
        orchestrator.respond(
            user_id="u",
            conversation_id="c",
            user_message="Any ideas?",
            persona_instruction="",
            recent_history=_history(earlier),
        )
    )
    assert len(generator.calls) == 2
    assert [s.title for s in result.suggestions] == ["Stretch for a minute"]
    assert result.repetition_adjustments == [REPEATED_SUGGESTION]


# --- frequency report ----------------------------------------------------------

from datetime import UTC, datetime  # noqa: E402

from backend.gmmar.repetition_report import ReplyRecord, format_report, load_records, summarize  # noqa: E402


def _record(adjustments, session_type="talk", day=1):
    return ReplyRecord(adjustments=adjustments, session_type=session_type, created_at=datetime(2026, 10, day, tzinfo=UTC))


def test_summary_counts_rates_and_retries():
    report = summarize([
        _record([]),
        _record([]),
        _record([REPEATED_OPENING]),
        _record([REPEATED_SENTENCE, UNRESOLVED], session_type="journal", day=2),
    ])
    overall = report["overall"]
    assert overall["checked"] == 4
    assert overall["repeated"] == 2
    assert overall["repetition_rate"] == 0.5
    assert overall["fixed_by_retry"] == 1
    assert overall["unresolved"] == 1
    assert overall["sent_with_repetition_rate"] == 0.25
    assert overall["by_problem"][REPEATED_OPENING] == {"count": 1, "rate": 0.25}
    assert report["by_session_type"]["journal"]["repeated"] == 1
    assert list(report["by_day"]) == ["2026-10-01", "2026-10-02"]
    assert "Repetition frequency" in format_report(report)


def test_empty_report_says_so():
    assert format_report(summarize([])).startswith("No checked replies yet")


def test_report_reads_stored_metadata_and_skips_unchecked_replies(monkeypatch):
    from test_conversation_api import _setup, _teardown

    async def run():
        main, engine, sessions, client, _ = await _setup(monkeypatch)
        try:
            created = (await client.post("/conversations", json={})).json()
            async with sessions() as session:
                async with session.begin():
                    for metadata in (
                        {"repetition_adjustments": []},
                        {"repetition_adjustments": [REPEATED_OPENING]},
                        {"question_policy": "blocked:pause"},  # never checked
                    ):
                        await main.conversation_repository.append(
                            session=session,
                            user_id="user-a",
                            conversation_id=created["id"],
                            role="assistant",
                            content="reply",
                            metadata=metadata,
                        )
            async with sessions() as session:
                records = await load_records(session)
            overall = summarize(records)["overall"]
            assert overall["checked"] == 2
            assert overall["repeated"] == 1
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
