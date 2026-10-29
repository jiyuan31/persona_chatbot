import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.conversation.repository import ConversationRepository
from backend.database.base import Base
from backend.database.models import Conversation, Message, User


def test_conversation_history_is_user_scoped_and_ordered():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        repository = ConversationRepository()
        now = datetime.now(UTC)

        async with sessions() as session:
            async with session.begin():
                session.add_all(
                    [
                        User(id="user-a"),
                        User(id="user-b"),
                        Conversation(
                            id="a-old",
                            user_id="user-a",
                            title="Older",
                            updated_at=now,  # rename/archive must not reorder
                            last_message_at=now - timedelta(days=1),
                        ),
                        Conversation(
                            id="a-new",
                            user_id="user-a",
                            title="Recent",
                            updated_at=now - timedelta(days=2),
                            last_message_at=now,
                        ),
                        Conversation(
                            id="a-archived",
                            user_id="user-a",
                            status="archived",
                        ),
                        Conversation(
                            id="b-private",
                            user_id="user-b",
                            title="Private",
                        ),
                    ]
                )
                session.add_all(
                    [
                        Message(
                            conversation_id="a-old",
                            user_id="user-a",
                            role="user",
                            content="Older question",
                            created_at=now - timedelta(days=1),
                        ),
                        Message(
                            conversation_id="a-new",
                            user_id="user-a",
                            role="user",
                            content="First question",
                            created_at=now - timedelta(minutes=1),
                        ),
                        Message(
                            conversation_id="a-new",
                            user_id="user-a",
                            role="assistant",
                            content="Latest answer",
                            created_at=now,
                        ),
                        Message(
                            conversation_id="b-private",
                            user_id="user-b",
                            role="user",
                            content="Private question",
                            created_at=now,
                        ),
                    ]
                )

            async with session.begin():
                conversations = await repository.list_for_user(
                    session=session,
                    user_id="user-a",
                )
                assert [item["id"] for item in conversations] == [
                    "a-new",
                    "a-old",
                ]
                assert conversations[0]["message_count"] == 2
                # Message text is never sent in the list.
                assert conversations[0]["preview"] is None
                older_page = await repository.list_for_user(
                    session=session,
                    user_id="user-a",
                    limit=1,
                    offset=1,
                )
                assert [item["id"] for item in older_page] == ["a-old"]

                assert await repository.get_owned(
                    session=session,
                    user_id="user-a",
                    conversation_id="b-private",
                ) is None
                transcript = await repository.get_transcript(
                    session=session,
                    user_id="user-a",
                    conversation_id="a-new",
                    limit=1,
                )
                assert [item["content"] for item in transcript] == [
                    "Latest answer"
                ]
                assert await repository.count_messages(
                    session=session,
                    user_id="user-a",
                    conversation_id="b-private",
                ) == 0

        await engine.dispose()

    asyncio.run(run())


def test_appending_message_updates_conversation_order():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        repository = ConversationRepository()

        async with sessions() as session:
            async with session.begin():
                await repository.ensure_user(session=session, user_id="user")
                conversation = Conversation(
                    id="conversation",
                    user_id="user",
                    updated_at=datetime(2000, 1, 1, tzinfo=UTC),
                    last_message_at=datetime(2000, 1, 1, tzinfo=UTC),
                )
                session.add(conversation)
                await session.flush()
                await repository.append(
                    session=session,
                    user_id="user",
                    conversation_id="conversation",
                    role="user",
                    content="Hello",
                )
                assert conversation.updated_at > datetime(
                    2000, 1, 1, tzinfo=UTC
                )
                assert conversation.last_message_at > datetime(
                    2000, 1, 1, tzinfo=UTC
                )

        await engine.dispose()

    asyncio.run(run())
