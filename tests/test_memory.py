import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.conversation.repository import ConversationRepository
from backend.database.base import Base
from backend.database.models import UserMemory
from backend.memory.models import (
    MemoryCandidate,
    MemorySensitivity,
    MemoryType,
)
from backend.memory.policy import (
    candidate_is_allowed,
    user_asked_not_to_remember,
)
from backend.memory.repository import MemoryRepository
from backend.memory.retrieval import select_memories_for_prompt
from backend.memory.summary import ConversationSummaryRepository


def make_candidate(**overrides):
    values = {
        "memory_type": MemoryType.STABLE_PREFERENCE,
        "key": "preferred_response_length",
        "value": "Prefers short answers",
        "confidence": 0.95,
        "sensitivity": MemorySensitivity.LOW,
        "explicitly_stated": True,
        "suitable_for_long_term_memory": True,
        "concise_reason": "Explicitly stated by the user",
    }
    values.update(overrides)
    return MemoryCandidate(**values)


def test_memory_policy_requires_explicit_low_risk_facts():
    assert candidate_is_allowed(make_candidate())
    assert not candidate_is_allowed(
        make_candidate(
            key="diagnosis_inferred",
            value="The user may have depression",
            explicitly_stated=False,
            sensitivity=MemorySensitivity.HIGH,
        )
    )
    assert not candidate_is_allowed(
        make_candidate(
            memory_type=MemoryType.TEMPORARY_CONTEXT,
            key="tomorrow_plan",
            value="Visiting the clinic tomorrow",
        )
    )
    assert not candidate_is_allowed(
        make_candidate(value="My password is secret123")
    )
    assert user_asked_not_to_remember(
        "I like gardening, but don't remember that."
    )
    assert not user_asked_not_to_remember("I like gardening.")


def test_retrieval_prioritizes_boundaries_and_limits_context():
    memories = [
        {
            "memory_type": "interest",
            "key": "gardening",
            "value": "Enjoys gardening",
        },
        {
            "memory_type": "avoided_topic",
            "key": "avoid_weight_loss",
            "value": "Does not want weight-loss advice",
        },
        {
            "memory_type": "routine",
            "key": "morning_walk",
            "value": "Usually walks in the morning",
        },
    ]

    selected = select_memories_for_prompt(
        memories=memories,
        user_message="Tell me about gardening",
        limit=2,
    )

    assert [item["type"] for item in selected] == [
        "avoided_topic",
        "interest",
    ]
    assert len(
        select_memories_for_prompt(
            memories=memories,
            user_message="anything",
            limit=0,
        )
    ) == 0


def test_memory_repository_requires_confirmation_and_scopes_ownership():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        conversations = ConversationRepository()
        repository = MemoryRepository()

        async with sessions() as session:
            async with session.begin():
                await conversations.ensure_user(
                    session=session,
                    user_id="user-a",
                )
                await conversations.ensure_conversation(
                    session=session,
                    user_id="user-a",
                    conversation_id="conversation-a",
                )
                message = await conversations.append(
                    session=session,
                    user_id="user-a",
                    conversation_id="conversation-a",
                    role="user",
                    content="I prefer short answers.",
                )
                pending = await repository.create_candidate(
                    session=session,
                    user_id="user-a",
                    conversation_id="conversation-a",
                    source_message_id=message["id"],
                    candidate=make_candidate(),
                )

            async with session.begin():
                assert await repository.get_active(
                    session=session,
                    user_id="user-a",
                ) == []
                assert await repository.decide(
                    session=session,
                    user_id="user-b",
                    memory_id=UUID(pending["id"]),
                    confirm=True,
                ) is None
                confirmed = await repository.decide(
                    session=session,
                    user_id="user-a",
                    memory_id=UUID(pending["id"]),
                    confirm=True,
                )
                assert confirmed is not None
                active = await repository.get_active(
                    session=session,
                    user_id="user-a",
                )
                assert len(active) == 1
                assert active[0]["value"] == "Prefers short answers"

                replacement = await repository.create_candidate(
                    session=session,
                    user_id="user-a",
                    conversation_id="conversation-a",
                    source_message_id=message["id"],
                    candidate=make_candidate(
                        value="Prefers detailed answers"
                    ),
                )
                await repository.decide(
                    session=session,
                    user_id="user-a",
                    memory_id=UUID(replacement["id"]),
                    confirm=True,
                )
                active = await repository.get_active(
                    session=session,
                    user_id="user-a",
                )
                assert len(active) == 1
                assert active[0]["value"] == "Prefers detailed answers"

                assert await repository.set_enabled(
                    session=session,
                    user_id="user-a",
                    enabled=False,
                ) is False
                assert await repository.is_enabled(
                    session=session,
                    user_id="user-a",
                ) is False

                await repository.delete(
                    session=session,
                    user_id="user-a",
                    memory_id=UUID(replacement["id"]),
                )
                assert await repository.get_active(
                    session=session,
                    user_id="user-a",
                ) == []

        await engine.dispose()

    asyncio.run(run())


def test_expired_memories_are_not_retrieved():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        conversations = ConversationRepository()
        repository = MemoryRepository()
        summaries = ConversationSummaryRepository()

        async with sessions() as session:
            async with session.begin():
                await conversations.ensure_user(
                    session=session,
                    user_id="user-a",
                )
                await conversations.ensure_conversation(
                    session=session,
                    user_id="user-a",
                    conversation_id="conversation-a",
                )
                message = await conversations.append(
                    session=session,
                    user_id="user-a",
                    conversation_id="conversation-a",
                    role="user",
                    content="This week I will visit the park.",
                )
                temporary = make_candidate(
                    memory_type=MemoryType.TEMPORARY_CONTEXT,
                    key="park_visit",
                    value="Plans to visit the park",
                    expires_in_days=1,
                )
                saved = await repository.create_candidate(
                    session=session,
                    user_id="user-a",
                    conversation_id="conversation-a",
                    source_message_id=message["id"],
                    candidate=temporary,
                )
                record = await session.get(
                    UserMemory,
                    UUID(saved["id"]),
                )
                assert record is not None
                record.status = "active"
                record.expires_at = datetime.now(UTC) - timedelta(days=1)

            async with session.begin():
                assert await repository.get_active(
                    session=session,
                    user_id="user-a",
                ) == []
                await summaries.save(
                    session=session,
                    user_id="user-a",
                    conversation_id="conversation-a",
                    summary="The user plans a park visit.",
                    covered_message_count=1,
                    last_message_id=message["id"],
                )
                summary = await summaries.get(
                    session=session,
                    user_id="user-a",
                    conversation_id="conversation-a",
                )
                assert summary is not None
                assert summary["covered_message_count"] == 1
        await engine.dispose()

    asyncio.run(run())


def test_bare_memory_values_get_a_label_from_the_key():
    from backend.memory.models import readable_memory_value

    # The offer shows only the value: "60" alone means nothing.
    assert readable_memory_value("user_age", "60") == "Age: 60"
    assert readable_memory_value("diet", "vegetarian") == "Diet: vegetarian"
    assert readable_memory_value("walk_minutes", "30 min") == "Walk minutes: 30 min"
    assert readable_memory_value("my_hobby", "  Gardening ") == "Hobby: Gardening"
    # Phrases that already make sense are kept.
    assert readable_memory_value("user_age", "Is 60 years old") == "Is 60 years old"
    assert (
        readable_memory_value("morning_drink", "Prefers tea in the morning")
        == "Prefers tea in the morning"
    )


def test_memory_candidates_are_stored_with_readable_values():
    from backend.memory.models import MemoryCandidate

    candidate = MemoryCandidate(
        memory_type="temporary_context",
        key="user_age",
        value="60",
        confidence=1.0,
        sensitivity="low",
        explicitly_stated=True,
        expires_in_days=365,
    )
    assert candidate.value == "Age: 60"
