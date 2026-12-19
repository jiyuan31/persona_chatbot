from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import UserMemory, UserMemorySetting
from .models import (
    CheckInFrequency,
    MemoryCandidate,
    MemorySensitivity,
    MemoryStatus,
    MemorySubject,
)
from .policy import care_recipient_value_is_allowed, memory_value_is_allowed


class MemoryValueNotAllowed(ValueError):
    """An edit that would put into a memory what may never be stored there."""


def check_in_frequency_of(setting: UserMemorySetting | None) -> CheckInFrequency:
    """The stored frequency; daily when unset or unknown (the old behaviour)."""
    try:
        return CheckInFrequency(getattr(setting, "check_in_frequency", None) or CheckInFrequency.DAILY)
    except ValueError:
        return CheckInFrequency.DAILY


class MemoryRepository:
    async def is_enabled(
        self,
        *,
        session: AsyncSession,
        user_id: str,
    ) -> bool:
        setting = await session.get(UserMemorySetting, user_id)
        return setting.memory_enabled if setting is not None else True

    async def is_mood_tracking_enabled(
        self,
        *,
        session: AsyncSession,
        user_id: str,
    ) -> bool:
        setting = await session.get(UserMemorySetting, user_id)
        return setting.mood_tracking_enabled if setting is not None else True

    async def get_check_in_frequency(
        self,
        *,
        session: AsyncSession,
        user_id: str,
    ) -> CheckInFrequency:
        setting = await session.get(UserMemorySetting, user_id)
        return check_in_frequency_of(setting)

    async def set_enabled(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        enabled: bool,
    ) -> bool:
        setting = await self.update_settings(
            session=session,
            user_id=user_id,
            memory_enabled=enabled,
        )
        return setting.memory_enabled

    async def update_settings(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        memory_enabled: bool | None = None,
        mood_tracking_enabled: bool | None = None,
        check_in_frequency: CheckInFrequency | None = None,
    ) -> UserMemorySetting:
        """Change the given settings; None leaves a setting as it is."""
        setting = await session.get(UserMemorySetting, user_id)
        if setting is None:
            setting = UserMemorySetting(
                user_id=user_id,
                memory_enabled=True,
                mood_tracking_enabled=True,
                check_in_frequency=CheckInFrequency.DAILY.value,
            )
            session.add(setting)
        if memory_enabled is not None:
            setting.memory_enabled = memory_enabled
        if mood_tracking_enabled is not None:
            setting.mood_tracking_enabled = mood_tracking_enabled
        if check_in_frequency is not None:
            setting.check_in_frequency = CheckInFrequency(check_in_frequency).value
        setting.updated_at = datetime.now(UTC)
        await session.flush()
        return setting

    async def get_active(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        now = datetime.now(UTC)
        statement = (
            select(UserMemory)
            .where(
                UserMemory.user_id == user_id,
                UserMemory.status == MemoryStatus.ACTIVE.value,
                or_(
                    UserMemory.expires_at.is_(None),
                    UserMemory.expires_at > now,
                ),
            )
            .order_by(
                UserMemory.last_used_at.desc().nullslast(),
                UserMemory.updated_at.desc(),
            )
            .limit(limit)
        )
        result = await session.execute(statement)
        return [self._to_dict(row) for row in result.scalars()]

    async def get_pending(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        limit: int = 1,
        include_care_recipient: bool = False,
        conversation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Pending offers; care-recipient ones only while the user is a caregiver.

        With ``conversation_id``, only offers made in that conversation: an
        offer shown in another conversation would seem to come from nowhere.
        """
        now = datetime.now(UTC)
        conditions = [
            UserMemory.user_id == user_id,
            UserMemory.status == MemoryStatus.PENDING.value,
            or_(
                UserMemory.expires_at.is_(None),
                UserMemory.expires_at > now,
            ),
        ]
        if conversation_id is not None:
            conditions.append(UserMemory.source_conversation_id == conversation_id)
        if not include_care_recipient:
            conditions.append(UserMemory.subject == MemorySubject.SELF.value)
        result = await session.execute(
            select(UserMemory)
            .where(*conditions)
            .order_by(UserMemory.created_at)
            .limit(limit)
        )
        return [self._to_dict(row) for row in result.scalars()]

    async def has_value(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        value: str,
        subject: MemorySubject = MemorySubject.SELF,
        include_pending: bool = True,
        include_declined: bool = False,
    ) -> bool:
        """Whether a kept or offered memory already says this, under any key
        ("daily_walking_goal" and "walking_goal" both "Wants to walk every day").
        ``include_pending=False``: only a kept one. ``include_declined``: also
        one the user turned down when it was offered."""
        statuses = [MemoryStatus.ACTIVE.value]
        if include_pending:
            statuses.append(MemoryStatus.PENDING.value)
        if include_declined:
            statuses.append(MemoryStatus.REJECTED.value)
        result = await session.execute(
            select(UserMemory.id)
            .where(
                UserMemory.user_id == user_id,
                UserMemory.subject == subject.value,
                UserMemory.status.in_(statuses),
                func.lower(func.trim(UserMemory.value)) == value.strip().lower(),
            )
            .limit(1)
        )
        return result.first() is not None

    async def find_current_by_key(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        key: str,
        subject: MemorySubject = MemorySubject.SELF,
    ) -> dict[str, Any] | None:
        # The same key can hold a fact about the user and one about the
        # person they care for (e.g. "bedtime"); they never replace each other.
        result = await session.execute(
            select(UserMemory)
            .where(
                UserMemory.user_id == user_id,
                UserMemory.key == key.strip().lower(),
                UserMemory.subject == subject.value,
                UserMemory.status.in_(
                    [
                        MemoryStatus.PENDING.value,
                        MemoryStatus.ACTIVE.value,
                    ]
                ),
            )
            .order_by(UserMemory.updated_at.desc())
            .limit(1)
        )
        memory = result.scalar_one_or_none()
        return self._to_dict(memory) if memory is not None else None

    async def create_candidate(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        conversation_id: str | None,
        source_message_id: str | None,
        candidate: MemoryCandidate,
        source_type: str = "model_extracted",
    ) -> dict[str, Any]:
        expires_at = (
            datetime.now(UTC) + timedelta(days=candidate.expires_in_days)
            if candidate.expires_in_days is not None
            else None
        )
        sensitivity = candidate.sensitivity
        if (
            candidate.subject == MemorySubject.CARE_RECIPIENT
            and sensitivity == MemorySensitivity.LOW
        ):
            # Facts about someone who did not agree to be remembered.
            sensitivity = MemorySensitivity.MEDIUM
        memory = UserMemory(
            user_id=user_id,
            memory_type=candidate.memory_type.value,
            key=candidate.key.strip().lower(),
            value=candidate.value.strip(),
            status=MemoryStatus.PENDING.value,
            confidence=candidate.confidence,
            sensitivity=sensitivity.value,
            subject=candidate.subject.value,
            source_conversation_id=conversation_id,
            source_message_id=UUID(source_message_id) if source_message_id else None,
            source_type=source_type,
            expires_at=expires_at,
            memory_metadata={
                "reason": candidate.concise_reason,
                "explicitly_stated": candidate.explicitly_stated,
            },
        )
        session.add(memory)
        await session.flush()
        return self._to_dict(memory)

    async def save_confirmed(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        candidate: MemoryCandidate,
        source_type: str,
        conversation_id: str | None = None,
        source_message_id: str | None = None,
    ) -> dict[str, Any]:
        """Save a memory the user asked for: no offer, it is active at once
        (and replaces an active memory with the same key, as confirming does)."""
        memory = await self.create_candidate(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
            source_message_id=source_message_id,
            candidate=candidate,
            source_type=source_type,
        )
        confirmed = await self.decide(
            session=session,
            user_id=user_id,
            memory_id=UUID(memory["id"]),
            confirm=True,
        )
        assert confirmed is not None
        return confirmed

    async def decide(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        memory_id: UUID,
        confirm: bool,
    ) -> dict[str, Any] | None:
        result = await session.execute(
            select(UserMemory).where(
                UserMemory.id == memory_id,
                UserMemory.user_id == user_id,
                UserMemory.status == MemoryStatus.PENDING.value,
            ).with_for_update()
        )
        memory = result.scalar_one_or_none()
        if memory is None:
            return None

        if confirm:
            old_result = await session.execute(
                select(UserMemory).where(
                    UserMemory.user_id == user_id,
                    UserMemory.key == memory.key,
                    UserMemory.subject == memory.subject,
                    UserMemory.status == MemoryStatus.ACTIVE.value,
                    UserMemory.id != memory.id,
                ).with_for_update()
            )
            for old_memory in old_result.scalars():
                old_memory.status = MemoryStatus.SUPERSEDED.value
                old_memory.updated_at = datetime.now(UTC)
            memory.status = MemoryStatus.ACTIVE.value
        else:
            memory.status = MemoryStatus.REJECTED.value

        memory.updated_at = datetime.now(UTC)
        await session.flush()
        return self._to_dict(memory)

    async def delete(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        memory_id: UUID,
    ) -> bool:
        result = await session.execute(
            select(UserMemory).where(
                UserMemory.id == memory_id,
                UserMemory.user_id == user_id,
            ).with_for_update()
        )
        memory = result.scalar_one_or_none()
        if memory is None:
            return False
        memory.status = MemoryStatus.DELETED.value
        memory.value = "[deleted]"
        memory.memory_metadata = {}
        memory.updated_at = datetime.now(UTC)
        await session.flush()
        return True

    async def discard_pending_from_messages(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        message_ids: list[str],
    ) -> None:
        """Drop unanswered offers drawn from messages the user edited away.

        Memories the user already confirmed are kept: they agreed to those.
        """
        if not message_ids:
            return
        await session.execute(
            update(UserMemory)
            .where(
                UserMemory.user_id == user_id,
                UserMemory.status == MemoryStatus.PENDING.value,
                UserMemory.source_message_id.in_([UUID(item) for item in message_ids]),
            )
            .values(
                status=MemoryStatus.DELETED.value,
                value="[deleted]",
                memory_metadata={},
                updated_at=datetime.now(UTC),
            )
        )

    async def delete_all(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        subject: MemorySubject | None = None,
    ) -> int:
        """Delete every memory, or only those about ``subject`` (pending ones too)."""
        now = datetime.now(UTC)
        conditions = [
            UserMemory.user_id == user_id,
            UserMemory.status != MemoryStatus.DELETED.value,
        ]
        if subject is not None:
            conditions.append(UserMemory.subject == subject.value)
        result = await session.execute(
            update(UserMemory)
            .where(*conditions)
            .values(
                status=MemoryStatus.DELETED.value,
                value="[deleted]",
                memory_metadata={},
                updated_at=now,
            )
        )
        return result.rowcount or 0

    async def update_value(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        memory_id: UUID,
        value: str,
    ) -> dict[str, Any] | None:
        if not memory_value_is_allowed("user_correction", value):
            return None
        result = await session.execute(
            select(UserMemory).where(
                UserMemory.id == memory_id,
                UserMemory.user_id == user_id,
                UserMemory.status == MemoryStatus.ACTIVE.value,
            ).with_for_update()
        )
        memory = result.scalar_one_or_none()
        if memory is None:
            return None
        # A memory about the person cared for keeps its stricter rule when
        # edited, as when it is added: no conditions or incidents ("Has
        # dementia"), which the general rules let through.
        if memory.subject == MemorySubject.CARE_RECIPIENT.value and not care_recipient_value_is_allowed(value):
            raise MemoryValueNotAllowed(value)
        memory.value = value.strip()
        memory.source_type = "user_correction"
        memory.updated_at = datetime.now(UTC)
        await session.flush()
        return self._to_dict(memory)

    async def record_use(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        memory_ids: list[str],
    ) -> None:
        if not memory_ids:
            return
        ids = [UUID(memory_id) for memory_id in memory_ids]
        result = await session.execute(
            select(UserMemory).where(
                UserMemory.id.in_(ids),
                UserMemory.user_id == user_id,
                UserMemory.status == MemoryStatus.ACTIVE.value,
            )
        )
        now = datetime.now(UTC)
        for memory in result.scalars():
            memory.last_used_at = now
            memory.use_count += 1
        await session.flush()

    @staticmethod
    def _to_dict(memory: UserMemory) -> dict[str, Any]:
        return {
            "id": str(memory.id),
            "memory_type": memory.memory_type,
            "key": memory.key,
            "value": memory.value,
            "status": memory.status,
            "confidence": memory.confidence,
            "sensitivity": memory.sensitivity,
            "subject": memory.subject or MemorySubject.SELF.value,
            "source_type": memory.source_type,
            "expires_at": (
                memory.expires_at.isoformat()
                if memory.expires_at is not None
                else None
            ),
            "last_used_at": (
                memory.last_used_at.isoformat()
                if memory.last_used_at is not None
                else None
            ),
            "use_count": memory.use_count,
        }
