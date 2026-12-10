""""Find a group": a reviewed directory of real groups run by other
organizations, and the card a reply offers when the user feels lonely or
asks about groups (backend/community)."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from backend.community.ingestion import ingest_groups, load_group_files
from backend.community.models import CommunityGroupInput
from backend.community.offer import (
    LONELY_OFFER_COOLDOWN,
    GroupOffer,
    decide_group_offer,
)
from backend.community.repository import CommunityGroupRepository
from backend.conversation.privacy import ConversationPrivacyMode
from backend.database.base import Base
from backend.database.models import Message
from backend.gmmar.models import Affect, GMMARStage, Subject, TurnAnalysis, UserIntent
from backend.gmmar.session_modes import SessionType
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel
from backend.schemas import ChatRequest, ChatResponse

GROUPS_DIRECTORY = Path(__file__).resolve().parents[1] / "resources" / "groups"
NOW = datetime(2026, 10, 28, tzinfo=UTC)


def group(**fields) -> CommunityGroupInput:
    values = {
        "external_id": "friendly-calls-en-us",
        "name": "Friendly Calls",
        "organization": "Example Org",
        "description": "A volunteer calls you for a chat each week.",
        "formats": ["phone"],
        "topics": ["friendship"],
        "cost": "free",
        "how_to_join": "Call the number.",
        "phone": "1-800-000-0000",
        "website": "https://example.org/calls",
        "area": "Anywhere in the U.S.",
        "locale": "en-US",
        "source_url": "https://example.org/calls",
        "status": "approved",
        "version": 1,
        "reviewed_at": "2026-10-01T00:00:00Z",
        "review_due_at": "2027-04-01T00:00:00Z",
        "reviewed_by": "Study team",
    }
    values.update(fields)
    return CommunityGroupInput.model_validate(values)


def analysis(**fields) -> TurnAnalysis:
    return TurnAnalysis(
        intent=fields.pop("intent", UserIntent.EMOTIONAL_DISCLOSURE),
        affect=fields.pop("affect", Affect.SAD),
        concise_reason="test",
        **fields,
    )


def test_an_approved_group_needs_a_person_to_have_checked_it():
    with pytest.raises(ValidationError):
        group(reviewed_by=None)
    with pytest.raises(ValidationError):
        group(review_due_at=None)
    # Not yet approved: nothing to check.
    assert group(status="under_review", reviewed_by=None, reviewed_at=None).status == "under_review"
    with pytest.raises(ValidationError):
        group(formats=["by_carrier_pigeon"])
    with pytest.raises(ValidationError):
        group(formats=[])
    # An online community run by its members.
    assert group(formats=["forum"], phone=None).formats == ["forum"]


def test_the_group_files_in_resources_are_valid():
    if not GROUPS_DIRECTORY.exists():
        pytest.skip("No resources/groups directory.")
    groups = load_group_files(GROUPS_DIRECTORY)
    ids = [item.external_id for item in groups]
    assert len(ids) == len(set(ids))


async def _sessions():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _add(sessions, *groups):
    repository = CommunityGroupRepository()
    async with sessions() as session:
        async with session.begin():
            for item in groups:
                await repository.upsert(session=session, group_input=item)


def test_only_approved_current_groups_for_the_locale_are_shown():
    async def run():
        engine, sessions = await _sessions()
        try:
            await _add(
                sessions,
                group(),
                group(external_id="draft", name="Draft", status="draft"),
                group(external_id="sg", name="Singapore", locale="en-SG"),
                group(
                    external_id="stale",
                    name="Stale",
                    review_due_at="2026-10-01T00:00:00Z",
                ),
            )
            repository = CommunityGroupRepository()
            async with sessions() as session:
                shown = await repository.list_shown(session=session, locale="en-US", now=NOW)
                assert [item.id for item in shown] == ["friendly-calls-en-us"]
                assert shown[0].formats == ["phone"]
                assert await repository.any_shown(session=session, locale="en-US", now=NOW)
                assert not await repository.any_shown(session=session, locale="en-GB", now=NOW)

            # Re-loading updates by external_id rather than adding a copy.
            await _add(sessions, group(name="Friendly Calls (renamed)"))
            async with sessions() as session:
                shown = await repository.list_shown(session=session, locale="en-US", now=NOW)
                assert [item.name for item in shown] == ["Friendly Calls (renamed)"]
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_a_group_whose_file_is_gone_is_retired():
    async def run():
        engine, sessions = await _sessions()
        try:
            dropped = group(external_id="dropped", name="Dropped Calls")

            async def load(*groups):
                async with sessions() as session:
                    async with session.begin():
                        return await ingest_groups(session=session, groups=list(groups))

            async def shown_ids():
                async with sessions() as session:
                    shown = await CommunityGroupRepository().list_shown(session=session, locale="en-US", now=NOW)
                    return [item.id for item in shown]

            assert await load(group(), dropped) == []
            # Its file was deleted: the next load has only the other one.
            assert await load(group()) == ["Dropped Calls"]
            assert await shown_ids() == ["friendly-calls-en-us"]
            # Already retired: not reported again.
            assert await load(group()) == []
            # Its file comes back: shown again.
            assert await load(group(), dropped) == []
            assert sorted(await shown_ids()) == ["dropped", "friendly-calls-en-us"]
            # A wrong or empty folder retires nothing.
            with pytest.raises(ValueError):
                await load()
            assert len(await shown_ids()) == 2
        finally:
            await engine.dispose()

    asyncio.run(run())


def offer(**fields):
    values = {
        "analysis": analysis(feels_lonely=True),
        "safety_level": SafetyLevel.NONE,
        "session_type": SessionType.TALK,
        "mood_tracking": True,
        "has_groups": True,
        "last_lonely_offer_at": None,
        "now": NOW,
    }
    values.update(fields)
    return decide_group_offer(**values)


def test_when_a_reply_offers_find_a_group():
    assert offer() == GroupOffer.LONELY
    assert offer(analysis=analysis(asks_about_groups=True)) == GroupOffer.ASKED
    assert offer(analysis=analysis()) is None
    assert offer(analysis=None) is None
    # Someone else's loneliness is not the user's.
    assert offer(analysis=analysis(feels_lonely=True, subject=Subject.CARE_RECIPIENT)) is None


def test_the_offer_never_pushes():
    # Nothing reviewed to show for the user's country.
    assert offer(has_groups=False) is None
    assert offer(analysis=analysis(asks_about_groups=True), has_groups=False) is None
    # The safety reply comes first.
    assert offer(safety_level=SafetyLevel.CAUTION) is None
    assert offer(analysis=analysis(asks_about_groups=True), safety_level=SafetyLevel.URGENT) is None
    # A space to reflect, not to be redirected.
    assert offer(session_type=SessionType.JOURNAL) is None
    # Loneliness is a mood: not used with "Track my mood" off. Asking still works.
    assert offer(mood_tracking=False) is None
    assert offer(analysis=analysis(asks_about_groups=True), mood_tracking=False) == GroupOffer.ASKED
    # At most once a week for loneliness; asking is always answered.
    recent = NOW - LONELY_OFFER_COOLDOWN + timedelta(hours=1)
    assert offer(last_lonely_offer_at=recent) is None
    assert offer(last_lonely_offer_at=NOW - LONELY_OFFER_COOLDOWN) == GroupOffer.LONELY
    assert offer(analysis=analysis(asks_about_groups=True), last_lonely_offer_at=recent) == GroupOffer.ASKED


def run_chat(monkeypatch, *, analyses, groups=(group(),), mood_tracking=True, private=False, caution=False):
    """Send one message per analysis and return each reply's metadata and response."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    turns = iter(analyses)
    current = {}

    class FakeSafetyService:
        async def assess(self, **_):
            if caution:
                return SafetyAssessment(
                    level=SafetyLevel.CAUTION,
                    category=SafetyCategory.OTHER,
                    source="test",
                    response_message="This is worth talking over with someone you trust.",
                    permitted_gmmar_context="A safety caution is active.",
                )
            return SafetyAssessment(level=SafetyLevel.NONE, category=SafetyCategory.NONE, source="test")

    async def analyze_turn(**_):
        return current["analysis"]

    async def respond(**kwargs):
        await kwargs["early_analysis"]
        return ChatResponse(message="That sounds hard.", gmmar_stage=GMMARStage.MIRROR)

    async def get_persona(_user_id, session=None):
        return {"values": {}, "onboarding_completed": True}

    async def get_avatar(_user_id, session=None):
        return {"source": "none"}

    async def get_profile(_user_id):
        return {"values": {"country": "united_states"}}

    async def nothing(**_kwargs):
        return None

    async def disabled(**_kwargs):
        return False

    async def tracking(**_kwargs):
        return mood_tracking

    async def no_sources(**_kwargs):
        return []

    monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
    monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
    monkeypatch.setattr(main.conversation_summary_repository, "get", nothing)
    monkeypatch.setattr(main.memory_repository, "is_enabled", disabled)
    monkeypatch.setattr(main.memory_repository, "is_mood_tracking_enabled", tracking)
    monkeypatch.setattr(main.chatbot_service, "analyze_turn", analyze_turn)
    monkeypatch.setattr(main.chatbot_service, "respond", respond)
    monkeypatch.setattr(main.knowledge_service, "search", no_sources)
    monkeypatch.setattr(main, "safety_service", FakeSafetyService())

    async def run():
        engine, sessions = await _sessions()
        try:
            await _add(sessions, *groups)
            responses = []
            async with sessions() as session:
                async with session.begin():
                    await main.conversation_repository.create(
                        session=session,
                        user_id="user",
                        conversation_id="talk",
                        privacy_mode=(
                            ConversationPrivacyMode.EPHEMERAL if private else ConversationPrivacyMode.SAVED
                        ),
                    )
                for turn in turns:
                    current["analysis"] = turn
                    responses.append(
                        await main.chat(
                            ChatRequest(conversation_id="talk", message="It's so quiet here."),
                            user_id="user",
                            session=session,
                        )
                    )
                rows = await session.execute(
                    select(Message.message_metadata)
                    .where(Message.role == "assistant")
                    .order_by(Message.created_at)
                )
                return [row[0] or {} for row in rows], responses
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_feeling_lonely_offers_groups_once_then_waits(monkeypatch):
    metadata, responses = run_chat(
        monkeypatch, analyses=[analysis(feels_lonely=True)] * 2 + [analysis(asks_about_groups=True)]
    )
    assert [item.get("group_offer") for item in metadata] == ["lonely", None, "asked"]
    assert [response.group_offer for response in responses] == ["lonely", None, "asked"]
    assert responses[0].assistant_message.metadata["group_offer"] == "lonely"


def test_no_offer_without_reviewed_groups(monkeypatch):
    metadata, _ = run_chat(
        monkeypatch,
        analyses=[analysis(asks_about_groups=True)],
        groups=(group(status="under_review", reviewed_by=None),),
    )
    assert "group_offer" not in metadata[0]


def test_no_offer_on_a_flagged_turn(monkeypatch):
    metadata, _ = run_chat(monkeypatch, analyses=[analysis(feels_lonely=True)], caution=True)
    assert "group_offer" not in metadata[0]


def test_private_sessions_answer_a_question_but_never_read_mood(monkeypatch):
    metadata, _ = run_chat(
        monkeypatch,
        analyses=[analysis(feels_lonely=True), analysis(asks_about_groups=True)],
        private=True,
    )
    assert [item.get("group_offer") for item in metadata] == [None, "asked"]


def test_groups_endpoint_lists_the_users_country(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main
    from backend.database.session import get_db_session
    from backend.dependencies import get_current_user_id

    async def get_profile(_user_id):
        return {"values": {"country": "united_states"}}

    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)

    async def run():
        engine, sessions = await _sessions()

        async def override_session():
            async with sessions() as session:
                yield session

        async def override_user():
            return "guest-user"

        await _add(sessions, group(), group(external_id="sg", locale="en-SG"))
        main.app.dependency_overrides[get_db_session] = override_session
        main.app.dependency_overrides[get_current_user_id] = override_user
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test")
        try:
            response = await client.get("/community/groups")
            assert response.status_code == 200
            body = response.json()
            assert body["locale"] == "en-US"
            assert [item["id"] for item in body["groups"]] == ["friendly-calls-en-us"]
            # Reviewer names and internal notes stay on the server.
            assert "reviewed_by" not in body["groups"][0]
            assert "metadata" not in body["groups"][0]
        finally:
            await client.aclose()
            main.app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


# --- Local groups: shown only to people in the area they serve ------------

from backend.community.local import local_groups_note, serves_location

LEHIGH = {
    "serves_places": ["Lehigh County", "Bethlehem", "Allentown", "Lehigh Valley"],
    "serves_state": "Pennsylvania",
    "area_scope": "county",
}


def local_group(**fields) -> CommunityGroupInput:
    values = {
        "external_id": "lehigh-caregivers-en-us",
        "name": "Lehigh Caregivers",
        "area": "Lehigh County, PA",
        "metadata": dict(LEHIGH),
    }
    values.update(fields)
    return group(**values)


@pytest.mark.parametrize(
    "location",
    ["Bethlehem", "bethlehem, pa", "Bethlehem, Pennsylvania", "Allentown PA 18101", "the Lehigh Valley"],
)
def test_a_local_group_serves_the_places_it_names(location):
    assert serves_location(LEHIGH, location)


@pytest.mark.parametrize(
    "location",
    ["", None, "Pittsburgh", "Bethlehem, GA", "Bethlehem Georgia", "Allentown, NJ", "Bethlehemville"],
)
def test_a_local_group_is_not_shown_elsewhere(location):
    assert not serves_location(LEHIGH, location)


def test_country_wide_groups_are_shown_wherever_the_user_lives():
    assert serves_location({}, "")
    assert serves_location({"browse_section": "support"}, "Bethlehem, GA")


def test_a_local_group_file_must_name_its_places_properly():
    with pytest.raises(ValidationError):
        local_group(metadata={"serves_places": [], "area_scope": "county"})
    with pytest.raises(ValidationError):
        local_group(metadata={"serves_places": "Bethlehem", "area_scope": "county"})
    with pytest.raises(ValidationError):
        local_group(
            metadata={"serves_places": ["Bethlehem"], "serves_state": "PA land", "area_scope": "county"}
        )
    with pytest.raises(ValidationError):
        local_group(metadata={"serves_state": "Pennsylvania"})
    # How big an area it serves is required, from a fixed list.
    with pytest.raises(ValidationError):
        local_group(metadata={"serves_places": ["Bethlehem"]})
    with pytest.raises(ValidationError):
        local_group(metadata={"serves_places": ["Bethlehem"], "area_scope": "city"})
    with pytest.raises(ValidationError):
        local_group(metadata={"area_scope": "county"})


def test_local_groups_are_shown_first_and_only_to_people_in_the_area():
    async def run():
        engine, sessions = await _sessions()
        try:
            await _add(sessions, group(), local_group())
            repository = CommunityGroupRepository()
            async with sessions() as session:
                nearby = await repository.list_shown(
                    session=session, locale="en-US", now=NOW, location="Bethlehem, PA"
                )
                assert [(item.id, item.local) for item in nearby] == [
                    ("lehigh-caregivers-en-us", True),
                    ("friendly-calls-en-us", False),
                ]
                for location in (None, "", "Bethlehem, GA"):
                    elsewhere = await repository.list_shown(
                        session=session, locale="en-US", now=NOW, location=location
                    )
                    assert [item.id for item in elsewhere] == ["friendly-calls-en-us"]
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_local_groups_are_listed_smallest_area_first():
    async def run():
        engine, sessions = await _sessions()
        try:
            await _add(
                sessions,
                group(),
                # Names chosen so that sorting by name alone would get it wrong.
                local_group(external_id="state", name="A Statewide Line", metadata={**LEHIGH, "area_scope": "state"}),
                local_group(external_id="region", name="B Valley Network", metadata={**LEHIGH, "area_scope": "region"}),
                local_group(external_id="county", name="C County Program"),
                local_group(external_id="town", name="Z Town Group", metadata={**LEHIGH, "area_scope": "town"}),
            )
            async with sessions() as session:
                shown = await CommunityGroupRepository().list_shown(
                    session=session, locale="en-US", now=NOW, location="Bethlehem"
                )
            assert [item.id for item in shown] == [
                "town", "county", "region", "state", "friendly-calls-en-us",
            ]
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_any_shown_ignores_local_groups_for_other_areas():
    async def run():
        engine, sessions = await _sessions()
        try:
            await _add(sessions, local_group())
            repository = CommunityGroupRepository()
            async with sessions() as session:
                assert await repository.any_shown(
                    session=session, locale="en-US", now=NOW, location="Allentown"
                )
                assert not await repository.any_shown(
                    session=session, locale="en-US", now=NOW, location="Pittsburgh"
                )
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_groups_endpoint_adds_local_groups_for_the_profile_city(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main
    from backend.database.session import get_db_session
    from backend.dependencies import get_current_user_id

    async def get_profile(_user_id):
        return {"values": {"country": "united_states", "location": "Bethlehem"}}

    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)

    async def run():
        engine, sessions = await _sessions()

        async def override_session():
            async with sessions() as session:
                yield session

        async def override_user():
            return "guest-user"

        await _add(sessions, group(), local_group())
        main.app.dependency_overrides[get_db_session] = override_session
        main.app.dependency_overrides[get_current_user_id] = override_user
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test")
        try:
            response = await client.get("/community/groups")
            assert response.status_code == 200
            groups = response.json()["groups"]
            assert [(item["id"], item["local"]) for item in groups] == [
                ("lehigh-caregivers-en-us", True),
                ("friendly-calls-en-us", False),
            ]
            # The places a group serves are internal; the card shows its area.
            assert "metadata" not in groups[0]
        finally:
            await client.aclose()
            main.app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


def test_the_local_groups_note_names_only_checked_groups():
    from backend.community.models import CommunityGroupOut

    listed = CommunityGroupOut(
        id="lehigh-caregivers-en-us",
        name="Lehigh Caregivers",
        organization="Example County",
        description="Help for caregivers.",
        formats=["phone"],
        topics=["caregivers"],
        cost="varies",
        how_to_join="Call the number.",
        phone="(610) 000-0000",
        website="https://example.org/caregivers",
        area="Lehigh County, PA",
        local=True,
    )
    note = local_groups_note([listed], has_location=True)
    assert note["type"] == "local_groups"
    assert "Lehigh Caregivers (Example County)" in note["content"]
    assert "(610) 000-0000" in note["content"]
    assert "Do not name any local group" in note["content"]
    # None for the user's city: say so plainly instead of only listing national ones.
    none_here = local_groups_note([], has_location=True)["content"]
    assert "do not have checked local listings" in none_here
    # No city in the profile: tell them they can add one.
    no_city = local_groups_note([], has_location=False)["content"]
    assert "add their country and city in Settings, under About you" in no_city


def test_the_repo_has_checked_lehigh_valley_groups():
    groups = {item.external_id: item for item in load_group_files(GROUPS_DIRECTORY)}
    local = [item for item in groups.values() if item.metadata.get("serves_places")]
    assert local, "expected at least one local group file"
    # Every local file covers the Lehigh Valley, and none leaks to another state.
    assert all(serves_location(item.metadata, "Bethlehem, PA") for item in local)
    assert all(serves_location(item.metadata, "Bethlehem") for item in local)
    assert not any(serves_location(item.metadata, "Bethlehem, GA") for item in local)
    assert not any(serves_location(item.metadata, "Boston") for item in local)
    # The county programmes stay in their counties; the statewide lines do not.
    county = [item for item in local if "County" in item.name]
    assert county and not any(serves_location(item.metadata, "Pittsburgh") for item in county)
    for statewide in ("pa-211-en-us", "pa-link-en-us"):
        assert serves_location(groups[statewide].metadata, "Pittsburgh")
        assert serves_location(groups[statewide].metadata, "Scranton, PA")


# --- Support and resources: sections and browsable articles -----------------

from backend.community.models import group_section
from backend.knowledge.browse import first_sentence, list_articles
from backend.knowledge.ingestion import ingest_resource
from backend.knowledge.models import KnowledgeResourceInput

RESOURCES_DIRECTORY = GROUPS_DIRECTORY.parent


def article(**fields) -> KnowledgeResourceInput:
    values = {
        "external_id": "respite-en-us",
        "title": "What Is Respite Care?",
        "publisher": "Example Institute",
        "source_url": "https://example.org/respite",
        "topic": "caregiving",
        "locale": "en-US",
        "audience": "caregivers",
        "status": "approved",
        "version": 1,
        "reviewed_at": "2026-10-01T00:00:00Z",
        "review_due_at": "2027-10-01T00:00:00Z",
        "reviewed_by": "Study team",
        "metadata": {"browse_section": "respite"},
        "sections": [
            {"heading": "What it is", "content": "Respite care gives a caregiver a short break. It can last hours."}
        ],
    }
    values.update(fields)
    return KnowledgeResourceInput.model_validate(values)


async def _add_articles(sessions, *articles):
    async with sessions() as session:
        async with session.begin():
            for item in articles:
                await ingest_resource(session=session, resource_input=item)


def test_group_section_uses_the_reviewer_choice_then_the_format():
    assert group_section(["phone"], {}) == "support"
    assert group_section(["online", "forum"], None) == "community"
    assert group_section(["phone"], {"browse_section": "practical"}) == "practical"
    # An unknown value falls back rather than inventing a section.
    assert group_section(["forum"], {"browse_section": "games"}) == "community"


def test_shown_groups_carry_their_section():
    async def run():
        engine, sessions = await _sessions()
        try:
            await _add(
                sessions,
                group(),
                group(external_id="board", name="Board", formats=["online", "forum"]),
                group(external_id="locator", name="Locator", metadata={"browse_section": "practical"}),
            )
            async with sessions() as session:
                shown = await CommunityGroupRepository().list_shown(session=session, locale="en-US", now=NOW)
            assert {item.id: item.section for item in shown} == {
                "board": "community",
                "friendly-calls-en-us": "support",
                "locator": "practical",
            }
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_only_tagged_approved_current_articles_are_listed():
    async def run():
        engine, sessions = await _sessions()
        try:
            await _add_articles(
                sessions,
                article(),
                article(external_id="learn-en-us", title="Wandering", metadata={"browse_section": "learn"}),
                # Chat-only: no browse_section.
                article(external_id="sleep-en-us", title="Sleep", metadata={}),
                article(external_id="draft-en-us", title="Draft", status="draft"),
                article(external_id="sg", title="Singapore", locale="en-SG"),
                article(external_id="stale-en-us", title="Stale", review_due_at="2026-10-01T00:00:00Z"),
            )
            async with sessions() as session:
                listed = await list_articles(session=session, locale="en-US", now=NOW)
            assert [(a.id, a.section) for a in listed] == [
                ("learn-en-us", "learn"),
                ("respite-en-us", "respite"),
            ]
            assert listed[1].summary == "Respite care gives a caregiver a short break."
            assert listed[1].source_url == "https://example.org/respite"
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_first_sentence():
    assert first_sentence("One. Two.") == "One."
    assert first_sentence("Is it? Yes.") == "Is it?"
    assert first_sentence("Only one sentence") == "Only one sentence"


def test_tagged_resource_files_use_known_sections():
    """Every browse_section in resources/ is one the page knows how to show."""
    import json

    for path in RESOURCES_DIRECTORY.rglob("*.json"):
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            continue
        chosen = (raw.get("metadata") or {}).get("browse_section")
        if chosen is None:
            continue
        allowed = {"support", "practical", "community"} if "groups" in path.parts else {"learn", "respite"}
        assert chosen in allowed, path


def test_articles_endpoint_lists_the_users_country(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main
    from backend.database.session import get_db_session
    from backend.dependencies import get_current_user_id

    async def get_profile(_user_id):
        return {"values": {"country": "united_states"}}

    monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)

    async def run():
        engine, sessions = await _sessions()

        async def override_session():
            async with sessions() as session:
                yield session

        async def override_user():
            return "guest-user"

        await _add_articles(sessions, article(), article(external_id="sg", locale="en-SG"))
        main.app.dependency_overrides[get_db_session] = override_session
        main.app.dependency_overrides[get_current_user_id] = override_user
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test")
        try:
            response = await client.get("/community/articles")
            assert response.status_code == 200
            body = response.json()
            assert body["locale"] == "en-US"
            assert [item["id"] for item in body["articles"]] == ["respite-en-us"]
            assert "reviewed_by" not in body["articles"][0]
            assert "license_notes" not in body["articles"][0]
        finally:
            await client.aclose()
            main.app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


def test_the_state_chosen_in_the_profile_goes_with_the_city():
    from backend.community.routes import profile_location

    def shown(**values):
        return serves_location(LEHIGH, profile_location({"country": "united_states", **values}))

    # The point of the list: Bethlehem, Georgia no longer sees a Pennsylvania group.
    assert shown(location="Bethlehem", us_state="pa")
    assert not shown(location="Bethlehem", us_state="ga")
    # Without a state, a shared name still matches both states, as before.
    assert shown(location="Bethlehem")
    # A state typed into the city box is left as typed.
    assert profile_location({"country": "united_states", "us_state": "pa", "location": "Bethlehem, GA"}) == "Bethlehem, GA"
    # The state alone finds state-wide groups; outside the US it is ignored.
    assert profile_location({"country": "united_states", "us_state": "pa", "location": ""}) == "Pennsylvania"
    assert profile_location({"country": "other", "us_state": "pa", "location": "Bethlehem"}) == "Bethlehem"
