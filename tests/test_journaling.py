import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.auth.repository import AuthRepository
from backend.database.base import Base
from backend.database.models import JournalEntry, User
from backend.gmmar.models import (
    Affect,
    ConversationState,
    GMMARStage,
    ResponseDraft,
    TurnAnalysis,
    UserIntent,
)
from backend.gmmar.orchestrator import GMMAROrchestrator
from backend.gmmar.session_modes import (
    SessionType,
    adjust_stage,
    enforce_journal_limits,
    journal_reply_problems,
)
from backend.journal.summary import JournalSummary
from backend.schemas import ChatRequest, ChatResponse
from test_conversation_api import _setup, _teardown

DISCLOSURE = TurnAnalysis(intent=UserIntent.EMOTIONAL_DISCLOSURE, affect=Affect.TIRED, concise_reason="test")
ADVICE = TurnAnalysis(intent=UserIntent.ADVICE_REQUEST, explicitly_requests_advice=True, concise_reason="test")


# --- stage rules -----------------------------------------------------------

def test_journaling_never_recommends_unless_asked():
    assert adjust_stage(GMMARStage.RECOMMEND, session_type=SessionType.JOURNAL, analysis=DISCLOSURE) == GMMARStage.MIRROR
    assert adjust_stage(GMMARStage.RECOMMEND, session_type=SessionType.JOURNAL, analysis=ADVICE) == GMMARStage.RECOMMEND
    # The Ask stage normally asks permission to advise; journaling reflects instead.
    assert adjust_stage(GMMARStage.ASK, session_type=SessionType.JOURNAL, analysis=DISCLOSURE) == GMMARStage.MIRROR
    # Talking freely is unchanged.
    assert adjust_stage(GMMARStage.RECOMMEND, session_type=SessionType.TALK, analysis=DISCLOSURE) == GMMARStage.RECOMMEND


def test_information_mode_answers_without_asking_permission():
    info = TurnAnalysis(intent=UserIntent.INFORMATION_REQUEST, concise_reason="test")
    assert adjust_stage(GMMARStage.ASK, session_type=SessionType.INFORMATION, analysis=info) == GMMARStage.MATCH


# --- fixed limits ------------------------------------------------------------

def test_journal_reply_problems():
    ok = "That sounds like a demanding day. Would you prefer to keep talking, reflect on what was hardest, or pause here?"
    assert journal_reply_problems(ok, advice_requested=False) == []
    assert journal_reply_problems(
        "Let's try a thought record to challenge that thought.", advice_requested=False
    ) == ["therapy_technique"]
    assert journal_reply_problems("You could try going to bed earlier.", advice_requested=False) == ["unrequested_advice"]
    assert journal_reply_problems("You could try going to bed earlier.", advice_requested=True) == []
    assert journal_reply_problems("How was lunch? And dinner?", advice_requested=False) == ["more_than_one_question"]
    # Talking about relationships or feelings is not advice.
    assert journal_reply_problems("It sounds like your sister really matters to you.", advice_requested=False) == []


def test_enforce_journal_limits_keeps_reflection_and_last_question():
    reply = (
        "That sounds exhausting. You could try a short walk tomorrow. "
        "Try this grounding exercise: name five things you see. "
        "What was the hardest part? Would you like to keep talking?"
    )
    assert enforce_journal_limits(reply, advice_requested=False) == (
        "That sounds exhausting. Would you like to keep talking?"
    )


# --- orchestrator ------------------------------------------------------------

class FakeAnalyzer:
    def __init__(self, analysis):
        self.analysis = analysis

    async def analyze(self, **_):
        return self.analysis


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


def _orchestrate(drafts, analysis=DISCLOSURE, session_type=SessionType.JOURNAL):
    generator = FakeGenerator(drafts)
    orchestrator = GMMAROrchestrator(analyzer=FakeAnalyzer(analysis), generator=generator, state_repository=FakeStates())
    result = asyncio.run(
        orchestrator.respond(
            user_id="u",
            conversation_id="c",
            user_message="Long day at the hospital with my mother.",
            persona_instruction="",
            recent_history=[],
            session_type=session_type,
        )
    )
    return result, generator


def test_orchestrator_passes_mode_instruction_and_accepts_a_good_reply():
    good = ResponseDraft(acknowledgment="That sounds like a long, tiring day.", question="Would you like to say more?")
    result, generator = _orchestrate([good])
    assert result.gmmar_stage == GMMARStage.MIRROR
    assert result.journal_adjustments == []
    assert "REFLECTIVE JOURNALING" in generator.calls[0]["mode_instruction"]
    assert len(generator.calls) == 1


def test_orchestrator_retries_then_trims_a_reply_that_breaks_the_limits():
    bad = ResponseDraft(
        acknowledgment="That sounds hard.",
        main_response="Let's try a thought record. You could try resting more.",
        question="How did that feel? What would help?",
    )
    still_bad = ResponseDraft(acknowledgment="That sounds hard.", main_response="Try box breathing tonight.")
    result, generator = _orchestrate([bad, still_bad])
    assert len(generator.calls) == 2  # one retry, with the broken rules named
    assert "BROKE THE JOURNALING RULES" in generator.calls[1]["mode_instruction"]
    # The one-question limit (gmmar/initiative.py) trims the second question
    # in every mode before the journaling check, so it is not reported here.
    assert set(result.journal_adjustments) == {"therapy_technique", "unrequested_advice"}
    assert result.message == "That sounds hard."
    assert journal_reply_problems(result.message, advice_requested=False) == []


def test_talk_mode_is_not_filtered():
    advice = ResponseDraft(acknowledgment="Sure.", main_response="You could try a short walk.")
    result, generator = _orchestrate([advice], session_type=SessionType.TALK)
    assert result.journal_adjustments == []
    assert "short walk" in result.message
    # Talk mode adds no mode rules, only this turn's follow-up-question rule.
    assert generator.calls[0]["mode_instruction"].startswith("FOLLOW-UP QUESTIONS")


# --- API ---------------------------------------------------------------------

def test_journal_session_chat_summary_and_entries(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        calls = {"respond": [], "extract": 0, "knowledge": 0}

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**kwargs):
            calls["respond"].append(kwargs)
            return ChatResponse(message="That sounds like a demanding day.", journal_adjustments=["unrequested_advice"])

        async def extract(**kwargs):
            calls["extract"] += 1
            raise AssertionError("journaling must not extract memories")

        async def retrieve(**kwargs):
            calls["knowledge"] += 1
            return []

        async def summarize(messages, *, session_type):
            assert [m["role"] for m in messages] == ["user", "assistant"]
            assert session_type == "journal"
            return JournalSummary(title="A demanding day", summary="You wrote about a tiring day.")

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.memory_extractor, "extract", extract)
        monkeypatch.setattr(main.knowledge_service, "retrieve", retrieve)
        monkeypatch.setattr(main, "safety_service", None)
        monkeypatch.setattr(main.app.state, "journal_summarizer", SimpleNamespace(summarize=summarize))
        try:
            created = await client.post(
                "/conversations", json={"session_type": "journal", "privacy_mode": "ephemeral"}
            )
            assert created.status_code == 201
            body = created.json()
            assert body["session_type"] == "journal"

            # Nothing to summarize before the user has written anything.
            early = await client.post(f"/conversations/{body['id']}/summary")
            assert early.status_code == 409

            async with sessions() as session:
                await main.chat(
                    ChatRequest(conversation_id=body["id"], message="I slept badly and work was hard."),
                    user_id="user-a",
                    session=session,
                )
            assert calls["respond"][0]["session_type"] == SessionType.JOURNAL
            assert calls["extract"] == 0  # no memories mid-reflection
            assert calls["knowledge"] == 0  # "I slept badly" is not a question
            detail = (await client.get(f"/conversations/{body['id']}")).json()
            assert detail["messages"][-1]["metadata"]["journal_adjustments"] == ["unrequested_advice"]

            summary = await client.post(f"/conversations/{body['id']}/summary")
            assert summary.status_code == 200
            assert summary.json() == {"title": "A demanding day", "summary": "You wrote about a tiring day."}
            # The summary is only shown, never stored on its own.
            async with sessions() as session:
                assert await session.scalar(select(func.count()).select_from(JournalEntry)) == 0

            saved = await client.post(
                "/users/me/summaries",
                json={"conversation_id": body["id"], "kind": "summary", "summary": "You wrote about a tiring day (edited)."},
            )
            assert saved.status_code == 201
            assert saved.json()["summary"].endswith("(edited).")
            assert saved.json()["transcript"] is None

            whole = await client.post(
                "/users/me/summaries",
                json={"conversation_id": body["id"], "kind": "entry", "summary": None},
            )
            assert "You: I slept badly and work was hard." in whole.json()["transcript"]

            missing = await client.post(
                "/users/me/summaries", json={"conversation_id": body["id"], "kind": "summary", "summary": "  "}
            )
            assert missing.status_code == 422

            # Ending the private session keeps what the user chose to save.
            assert (await client.delete(f"/conversations/{body['id']}")).status_code == 204
            entries = (await client.get("/users/me/summaries")).json()["entries"]
            assert len(entries) == 2
            assert all(e["conversation_id"] is None for e in entries)

            # Other users cannot see or delete them; the owner can.
            current["user"] = "user-b"
            assert (await client.get("/users/me/summaries")).json()["entries"] == []
            assert (await client.delete(f"/users/me/summaries/{entries[0]['id']}")).status_code == 404
            current["user"] = "user-a"
            assert (await client.delete(f"/users/me/summaries/{entries[0]['id']}")).status_code == 204
            assert len((await client.get("/users/me/summaries")).json()["entries"]) == 1
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_signing_in_moves_a_guests_saved_summaries():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with sessions() as session, session.begin():
                session.add_all([
                    User(id="guest", account_type="guest"),
                    User(id="account", account_type="account"),
                ])
                await session.flush()
                session.add(
                    JournalEntry(
                        id="entry-1",
                        user_id="guest",
                        kind="summary",
                        title="Reflection",
                        summary="A quiet day in the garden.",
                        created_at=datetime.now(UTC),
                    )
                )
            async with sessions() as session, session.begin():
                await AuthRepository().merge_guest_into_account(
                    session=session, guest_user_id="guest", account_user_id="account"
                )
            async with sessions() as session:
                owners = (await session.execute(select(JournalEntry.user_id))).scalars().all()
            assert owners == ["account"]
        finally:
            await engine.dispose()

    asyncio.run(run())
