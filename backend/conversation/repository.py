from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import Conversation, Message, User


class ConversationRepository:
    async def ensure_user(
        self,
        *,
        session: AsyncSession,
        user_id: str,
    ) -> None:
        if await session.get(User, user_id) is None:
            session.add(User(id=user_id, is_active=True))
            await session.flush()

    async def ensure_conversation(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
    ) -> Conversation:
        conversation = await session.get(Conversation, conversation_id)

        if conversation is not None:
            if conversation.user_id != user_id:
                raise PermissionError(
                    "Conversation does not belong to user."
                )
            return conversation
        conversation = Conversation(
            id=conversation_id,
            user_id=user_id,
            status="active",
        )
        session.add(conversation)
        await session.flush()
        return conversation

    async def count_messages(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
    ) -> int:
        result = await session.execute(
            select(func.count(Message.id)).where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
        )
        return int(result.scalar_one())

    async def get_after(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        offset: int,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        statement = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
            .order_by(Message.created_at, Message.id)
            .offset(offset)
            .limit(limit)
        )
        result = await session.execute(statement)
        return [
            {
                "id": str(message.id),
                "role": message.role,
                "content": message.content,
            }
            for message in result.scalars()
        ]

    async def append(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        await self.ensure_conversation(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )

        message = Message(
            conversation_id=conversation_id,
            user_id=user_id,
            role=role,
            content=content,
            message_metadata=deepcopy(metadata or {}),
            created_at=datetime.now(UTC),
        )

        session.add(message)
        await session.flush()

        return {
            "id": str(message.id),
            "conversation_id": conversation_id,
            "user_id": user_id,
            "role": role,
            "content": content,
            "metadata": deepcopy(message.message_metadata),
            "created_at": message.created_at,
        }

    async def get_recent(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        statement = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )

        result = await session.execute(statement)
        messages = list(result.scalars())
        messages.reverse()

        return [
            {
                "role": message.role,
                "content": message.content,
                "metadata": deepcopy(message.message_metadata),
                "created_at": message.created_at.isoformat(),
            }
            for message in messages
        ]
