from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import (
    ActivityInteraction,
    AppFeedback,
    AuthSession,
    Conversation,
    ConversationStateRecord,
    ConversationSummary,
    ExternalIdentity,
    GameSessionRecord,
    JournalEntry,
    Message,
    MessageFeedback,
    MoodCheckIn,
    PasswordCredential,
    PushSubscription,
    QuestionnaireResponse,
    Reminder,
    SafetyEvent,
    User,
    UserAccessibilityPreferences,
    UserAvatar,
    UserMemory,
    UserMemorySetting,
    UserPersona,
    UserPhoto,
    UserProfile,
)
from .tokens import create_raw_session_token, hash_session_token


class UsernameTakenError(ValueError):
    """Another account already has this username (in any letter case)."""


class AuthRepository:
    async def create_guest_session(
        self,
        *,
        session: AsyncSession,
        duration_days: int,
        user_agent_hash: str | None = None,
    ) -> tuple[User, AuthSession, str]:
        user = User(
            id=str(uuid4()),
            account_type="guest",
            is_active=True,
        )
        session.add(user)
        await session.flush()

        raw_token = create_raw_session_token()
        auth_session = AuthSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_token),
            session_type="guest",
            expires_at=datetime.now(UTC) + timedelta(days=duration_days),
            user_agent_hash=user_agent_hash,
        )
        session.add(auth_session)
        await session.flush()
        return user, auth_session, raw_token

    async def resolve_session(
        self,
        *,
        session: AsyncSession,
        raw_token: str,
    ) -> tuple[User, AuthSession] | None:
        statement = (
            select(AuthSession, User)
            .join(User, User.id == AuthSession.user_id)
            .where(
                AuthSession.token_hash == hash_session_token(raw_token),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > datetime.now(UTC),
                User.is_active.is_(True),
                User.merged_into_user_id.is_(None),
            )
        )
        result = await session.execute(statement)
        row = result.one_or_none()
        if row is None:
            return None

        auth_session, user = row
        auth_session.last_used_at = datetime.now(UTC)
        await session.flush()
        return user, auth_session

    async def create_account_session(
        self,
        *,
        session: AsyncSession,
        user: User,
        duration_days: int,
    ) -> tuple[AuthSession, str]:
        raw_token = create_raw_session_token()
        auth_session = AuthSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_token),
            session_type="account",
            expires_at=datetime.now(UTC) + timedelta(days=duration_days),
        )
        session.add(auth_session)
        await session.flush()
        return auth_session, raw_token

    async def find_password_account(
        self,
        *,
        session: AsyncSession,
        username_key: str,
    ) -> tuple[PasswordCredential, User] | None:
        """The active account with this username, if there is one."""
        result = await session.execute(
            select(PasswordCredential, User)
            .join(User, User.id == PasswordCredential.user_id)
            .where(
                PasswordCredential.username_key == username_key,
                User.is_active.is_(True),
                User.merged_into_user_id.is_(None),
            )
        )
        row = result.one_or_none()
        return (row[0], row[1]) if row is not None else None

    async def password_username(
        self,
        *,
        session: AsyncSession,
        user_id: str,
    ) -> str | None:
        result = await session.execute(
            select(PasswordCredential.username).where(
                PasswordCredential.user_id == user_id
            )
        )
        return result.scalar_one_or_none()

    async def register_password_account(
        self,
        *,
        session: AsyncSession,
        guest_user_id: str,
        username: str,
        username_key: str,
        password_hash: str,
    ) -> User:
        """Turn this guest into an account with a username and password.

        The same user row, so everything the guest did stays where it is;
        the guest's sessions end, and the caller starts an account session.
        """
        user = await session.get(User, guest_user_id, with_for_update=True)
        if user is None or user.account_type != "guest" or not user.is_active:
            raise ValueError("Guest user is invalid.")
        taken = await session.execute(
            select(PasswordCredential.id).where(
                PasswordCredential.username_key == username_key
            )
        )
        if taken.first() is not None:
            raise UsernameTakenError(username)
        try:
            async with session.begin_nested():
                user.account_type = "account"
                user.display_name = username
                session.add(
                    PasswordCredential(
                        user_id=user.id,
                        username=username,
                        username_key=username_key,
                        password_hash=password_hash,
                    )
                )
                await session.flush()
        except IntegrityError as exc:
            # Someone took the name between the check and the insert.
            raise UsernameTakenError(username) from exc
        await session.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(UTC))
        )
        await session.flush()
        return user

    async def account_exists(
        self,
        *,
        session: AsyncSession,
        issuer: str,
        subject: str,
    ) -> bool:
        """Whether this provider identity already has an account (a returning user)."""
        result = await session.execute(
            select(ExternalIdentity.id).where(
                ExternalIdentity.issuer == issuer,
                ExternalIdentity.subject == subject,
            )
        )
        return result.first() is not None

    async def find_or_create_account_user(
        self,
        *,
        session: AsyncSession,
        issuer: str,
        subject: str,
        claims: dict[str, Any],
    ) -> User:
        result = await session.execute(
            select(ExternalIdentity, User)
            .join(User, User.id == ExternalIdentity.user_id)
            .where(
                ExternalIdentity.issuer == issuer,
                ExternalIdentity.subject == subject,
            )
            .with_for_update()
        )
        row = result.one_or_none()
        if row is not None:
            identity, user = row
            identity.email = claims.get("email")
            identity.email_verified = claims.get("email_verified") is True
            identity.profile = {
                "name": claims.get("name"),
                "preferred_username": claims.get("preferred_username"),
            }
            if claims.get("name"):
                user.display_name = str(claims["name"])[:200]
            await session.flush()
            return user

        try:
            async with session.begin_nested():
                user = User(
                    id=str(uuid4()),
                    account_type="account",
                    display_name=(
                        str(claims["name"])[:200] if claims.get("name") else None
                    ),
                    is_active=True,
                )
                session.add(user)
                await session.flush()
                session.add(
                    ExternalIdentity(
                        user_id=user.id,
                        issuer=issuer,
                        subject=subject,
                        email=claims.get("email"),
                        email_verified=claims.get("email_verified") is True,
                        profile={
                            "name": claims.get("name"),
                            "preferred_username": claims.get("preferred_username"),
                        },
                    )
                )
                await session.flush()
                return user
        except IntegrityError:
            result = await session.execute(
                select(ExternalIdentity, User)
                .join(User, User.id == ExternalIdentity.user_id)
                .where(
                    ExternalIdentity.issuer == issuer,
                    ExternalIdentity.subject == subject,
                )
                .with_for_update()
            )
            row = result.one_or_none()
            if row is None:
                raise
            identity, user = row
            identity.email = claims.get("email")
            identity.email_verified = claims.get("email_verified") is True
            identity.profile = {
                "name": claims.get("name"),
                "preferred_username": claims.get("preferred_username"),
            }
            if claims.get("name"):
                user.display_name = str(claims["name"])[:200]
            await session.flush()
            return user

    async def merge_guest_into_account(
        self,
        *,
        session: AsyncSession,
        guest_user_id: str,
        account_user_id: str,
    ) -> None:
        if guest_user_id == account_user_id:
            raise ValueError("A guest identity cannot be merged into itself.")

        guest = await session.get(User, guest_user_id, with_for_update=True)
        account = await session.get(User, account_user_id, with_for_update=True)
        if guest is not None and guest.merged_into_user_id == account_user_id:
            return
        if guest is None or guest.account_type != "guest" or not guest.is_active:
            raise ValueError("Guest user is invalid.")
        if account is None or account.account_type != "account" or not account.is_active:
            raise ValueError("Account user is invalid.")

        await session.execute(
            update(Conversation)
            .where(Conversation.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(Message)
            .where(Message.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(ConversationStateRecord)
            .where(ConversationStateRecord.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(ConversationSummary)
            .where(ConversationSummary.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        # Saved summaries outlive their conversations, so they move on their own.
        await session.execute(
            update(JournalEntry)
            .where(JournalEntry.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(UserMemory)
            .where(UserMemory.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(SafetyEvent)
            .where(SafetyEvent.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(MessageFeedback)
            .where(MessageFeedback.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(AppFeedback)
            .where(AppFeedback.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(Reminder)
            .where(Reminder.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(QuestionnaireResponse)
            .where(QuestionnaireResponse.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(MoodCheckIn)
            .where(MoodCheckIn.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(UserPhoto)
            .where(UserPhoto.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        # The same device keeps getting the moved reminders' notifications.
        await session.execute(
            update(PushSubscription)
            .where(PushSubscription.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(ActivityInteraction)
            .where(ActivityInteraction.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )
        await session.execute(
            update(GameSessionRecord)
            .where(GameSessionRecord.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )

        await self._move_singleton(
            session=session,
            model=UserPersona,
            guest_user_id=guest_user_id,
            account_user_id=account_user_id,
        )
        await self._move_singleton(
            session=session,
            model=UserAvatar,
            guest_user_id=guest_user_id,
            account_user_id=account_user_id,
        )
        await self._move_singleton(
            session=session,
            model=UserAccessibilityPreferences,
            guest_user_id=guest_user_id,
            account_user_id=account_user_id,
        )
        await self._move_singleton(
            session=session,
            model=UserProfile,
            guest_user_id=guest_user_id,
            account_user_id=account_user_id,
        )

        account_memory_setting = await session.get(
            UserMemorySetting,
            account_user_id,
        )
        if account_memory_setting is None:
            await session.execute(
                update(UserMemorySetting)
                .where(UserMemorySetting.user_id == guest_user_id)
                .values(user_id=account_user_id)
            )

        now = datetime.now(UTC)
        guest.merged_into_user_id = account_user_id
        guest.is_active = False
        await session.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == guest_user_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await session.flush()

    @staticmethod
    async def _move_singleton(
        *,
        session: AsyncSession,
        model: Any,
        guest_user_id: str,
        account_user_id: str,
    ) -> None:
        target = await session.execute(
            select(model.id).where(model.user_id == account_user_id).limit(1)
        )
        if target.scalar_one_or_none() is not None:
            return
        await session.execute(
            update(model)
            .where(model.user_id == guest_user_id)
            .values(user_id=account_user_id)
        )

    async def revoke_session(
        self,
        *,
        session: AsyncSession,
        session_id: str,
        user_id: str,
    ) -> bool:
        auth_session = await session.get(AuthSession, UUID(session_id))
        if auth_session is None or auth_session.user_id != user_id:
            return False
        if auth_session.revoked_at is None:
            auth_session.revoked_at = datetime.now(UTC)
            await session.flush()
        return True
