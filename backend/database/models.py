import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from sqlalchemy.dialects.postgresql import JSONB
except ImportError:  # pragma: no cover - fallback for SQLite use
    from sqlalchemy import JSON as JSONB

from .base import Base, TimestampMixin


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    account_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="guest",
        server_default="guest",
    )
    display_name: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )
    merged_into_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "account_type IN ('guest', 'account')",
            name="valid_user_account_type",
        ),
    )


class AuthSession(Base, TimestampMixin):
    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
        nullable=False,
    )
    session_type: Mapped[str] = mapped_column(String(20), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=False,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    user_agent_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "session_type IN ('guest', 'account')",
            name="valid_auth_session_type",
        ),
    )


class AuthRateLimit(Base):
    __tablename__ = "auth_rate_limits"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=False,
    )
    request_count: Mapped[int] = mapped_column(Integer, nullable=False)


class ExternalIdentity(Base, TimestampMixin):
    __tablename__ = "external_identities"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    issuer: Mapped[str] = mapped_column(String(500), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    email_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    profile: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    __table_args__ = (
        UniqueConstraint(
            "issuer",
            "subject",
            name="uq_external_identity_issuer_subject",
        ),
    )


class PasswordCredential(Base, TimestampMixin):
    """A username and password for an account (backend/auth/passwords.py).

    `username` is kept as typed, for showing; `username_key` is its
    case-folded form, so "Mary" and "mary" are the same account."""

    __tablename__ = "password_credentials"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    username: Mapped[str] = mapped_column(String(30), nullable=False)
    username_key: Mapped[str] = mapped_column(
        String(30),
        unique=True,
        nullable=False,
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)


class LoginFlow(Base, TimestampMixin):
    __tablename__ = "login_flows"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    guest_user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    state_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
    )
    nonce_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    code_verifier_encrypted: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    account_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    account_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    merged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Where the sign-in was started: "welcome" (before setup), "account", or
    # "hint" (the Account page, reached from the note after a first save).
    # NULL for flows started before this was recorded.
    source: Mapped[str | None] = mapped_column(String(20), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed', 'expired')",
            name="valid_login_flow_status",
        ),
    )


class UserPersona(Base, TimestampMixin):
    __tablename__ = "user_personas"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )

    values: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    onboarding_completed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )


class UserPersonaVersion(Base):
    __tablename__ = "user_persona_versions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    persona_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_personas.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    version: Mapped[int] = mapped_column(Integer, nullable=False)
    values: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    change_source: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="settings_form",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("persona_id", "version", name="uq_persona_version"),
    )


class UserAccessibilityPreferences(Base, TimestampMixin):
    __tablename__ = "user_accessibility_preferences"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    values: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )


class UserProfile(Base, TimestampMixin):
    __tablename__ = "user_profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    values: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )
    onboarding_completed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )


class UserAvatar(Base, TimestampMixin):
    __tablename__ = "user_avatars"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )

    source: Mapped[str] = mapped_column(String(20), nullable=False)
    portrait_asset_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    configuration: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __table_args__ = (
        CheckConstraint(
            "source IN ('none', 'catalog', 'generated', 'uploaded')",
            name="valid_avatar_source",
        ),
    )


class UserAvatarVersion(Base):
    __tablename__ = "user_avatar_versions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    avatar_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_avatars.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    version: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    portrait_asset_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    configuration: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    change_source: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="avatar_selection",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("avatar_id", "version", name="uq_avatar_version"),
    )


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
    )
    # Set in Python whenever a message is appended. Used for list ordering so
    # renaming or archiving never moves a conversation.
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    # "saved" or "ephemeral" (private session); see conversation/privacy.py.
    privacy_mode: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="saved",
        server_default="saved",
    )
    # Private sessions only: when the conversation is permanently deleted.
    # Pushed back on every message.
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # What the user chose to do: talk, journal, information or plan
    # (see conversation/session_modes.py).
    session_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="talk",
        server_default="talk",
    )
    # Who the conversation is mainly about: "self", or "care" when a
    # caregiver started it with "Help caring for someone" (caregiver mode).
    focus: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="self",
        server_default="self",
    )
    # A saved Journal summary the user chose to start this conversation
    # from; its summary is given to the model as context. No database
    # foreign key (journal_entries already points here, and SQLite does not
    # enforce them): deleting the entry clears this in code.
    context_entry_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # An album photo the user chose to talk about ("Talk about this photo",
    # backend/photos): its title, date and story, never the picture, are
    # given to the model as context. No foreign key, as above: a deleted
    # photo is simply not found.
    context_photo_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # "Remember something from today" (after Pause here) looked at the
    # user's messages up to this moment; the next offer looks only at later
    # ones, so nothing is offered twice. None: not offered yet.
    memory_review_through: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    @property
    def allow_memory_extraction(self) -> bool:
        # Derived rather than stored, so it can never disagree with the mode.
        # Journaling never creates memories mid-reflection.
        return self.privacy_mode == "saved" and self.session_type != "journal"

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'completed', 'archived', 'deleted')",
            name="valid_conversation_status",
        ),
        CheckConstraint(
            "privacy_mode IN ('saved', 'ephemeral')",
            name="valid_conversation_privacy_mode",
        ),
        CheckConstraint(
            "session_type IN ('talk', 'journal', 'information', 'plan')",
            name="valid_conversation_session_type",
        ),
        CheckConstraint(
            "focus IN ('self', 'care')",
            name="valid_conversation_focus",
        ),
        Index("ix_conversations_privacy_expires", "privacy_mode", "expires_at"),
        Index("ix_conversations_user_created", "user_id", "created_at"),
        Index(
            "ix_conversations_user_status_last_message",
            "user_id",
            "status",
            "last_message_at",
        ),
    )


class JournalEntry(Base):
    """A reflection the user explicitly chose to keep. Nothing is saved here
    automatically; it survives even if its (private) conversation is purged."""

    __tablename__ = "journal_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    # "summary": only the (user-reviewed) summary. "entry": summary plus
    # the full transcript copied at the moment of saving.
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("kind IN ('summary', 'entry')", name="valid_journal_entry_kind"),
        Index("ix_journal_entries_user_created", "user_id", "created_at"),
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    message_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant', 'system')",
            name="valid_message_role",
        ),
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
    )


class MessageFeedback(Base, TimestampMixin):
    """A thumbs up/down the user gave one assistant reply (backend/feedback).

    ``context`` copies the reply's non-text metadata when it is rated, so the
    rating stays usable after the reply is deleted: a purged conversation or
    an edited turn detaches it (``message_id`` and ``conversation_id`` become
    NULL) and clears ``comment``, which may quote the conversation.
    """

    __tablename__ = "message_feedback"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    # +1 helpful, -1 not helpful.
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    reasons: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    __table_args__ = (
        CheckConstraint("rating IN (-1, 1)", name="valid_feedback_rating"),
        UniqueConstraint("message_id", "user_id", name="uq_message_feedback_message_user"),
    )


class ConversationStateRecord(Base, TimestampMixin):
    __tablename__ = "conversation_states"

    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        primary_key=True,
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    state: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class SafetyEvent(Base):
    __tablename__ = "safety_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    # Nullable so the safety record (no message text) outlives a private
    # conversation that is purged; see conversation/privacy.py.
    conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    # Set when a typed game answer was flagged; the only link for games
    # played on the Games page, which belong to no conversation.
    game_session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    level: Mapped[str] = mapped_column(String(20), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    rule_ids: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    needs_human_review: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )


class UserMemorySetting(Base):
    __tablename__ = "user_memory_settings"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    memory_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
    # Whether the user's mood on each turn is recorded (message metadata
    # "affect"); separate from memory, which the user confirms item by item.
    mood_tracking_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    # How often the app itself asks how the user is: the daily mood question
    # and, for caregivers, the "How are you holding up?" check-in
    # (memory/models.py CheckInFrequency).
    check_in_frequency: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="daily",
        server_default="daily",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )


class UserMemory(Base, TimestampMixin):
    __tablename__ = "user_memories"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    memory_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
    )
    confidence: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
    )
    sensitivity: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="low",
    )
    source_conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="model_extracted",
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    use_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    # Who the memory is about: the user, or the person they care for
    # (caregiver mode, see backend/memory/policy.py).
    subject: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="self",
        server_default="self",
    )
    memory_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
    )

    __table_args__ = (
        CheckConstraint(
            "memory_type IN ("
            "'stable_preference', 'routine', 'interest', 'goal', "
            "'accessibility_need', 'avoided_topic', "
            "'rejected_suggestion', 'temporary_context')",
            name="valid_memory_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'active', 'rejected', 'superseded', 'deleted')",
            name="valid_memory_status",
        ),
        CheckConstraint(
            "sensitivity IN ('low', 'medium', 'high')",
            name="valid_memory_sensitivity",
        ),
        CheckConstraint(
            "subject IN ('self', 'care_recipient')",
            name="valid_memory_subject",
        ),
        Index(
            "ix_user_memories_active",
            "user_id",
            "status",
            "memory_type",
        ),
        Index(
            "ix_user_memories_user_key_status",
            "user_id",
            "key",
            "status",
        ),
    )


class KnowledgeResource(Base, TimestampMixin):
    __tablename__ = "knowledge_resources"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    external_id: Mapped[str] = mapped_column(
        String(150),
        unique=True,
        index=True,
        nullable=False,
    )

    title: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    publisher: Mapped[str] = mapped_column(
        String(300),
        nullable=False,
    )

    source_url: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    topic: Mapped[str] = mapped_column(
        String(100),
        index=True,
        nullable=False,
    )

    locale: Mapped[str] = mapped_column(
        String(20),
        index=True,
        nullable=False,
        default="en-US",
    )

    audience: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="older_adults",
    )

    status: Mapped[str] = mapped_column(
        String(30),
        index=True,
        nullable=False,
        default="draft",
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    published_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    review_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    reviewed_by: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    license_notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    resource_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'under_review', 'approved', 'retired')",
            name="valid_knowledge_status",
        ),
    )


class KnowledgeChunk(Base, TimestampMixin):
    __tablename__ = "knowledge_chunks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("knowledge_resources.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    heading: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    token_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    chunk_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
    )

    __table_args__ = (
        Index(
            "ix_knowledge_chunk_resource_index",
            "resource_id",
            "chunk_index",
            unique=True,
        ),
    )


class ConversationSummary(Base, TimestampMixin):
    __tablename__ = "conversation_summaries"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    covered_message_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    last_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    summary_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
    )


class Activity(Base, TimestampMixin):
    __tablename__ = "activities"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    locale: Mapped[str] = mapped_column(
        String(20), index=True, nullable=False, default="en-US"
    )
    status: Mapped[str] = mapped_column(
        String(30), index=True, nullable=False, default="draft"
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    duration_text: Mapped[str | None] = mapped_column(String(100), nullable=True)
    intensity: Mapped[str] = mapped_column(
        String(30), nullable=False, default="light"
    )
    instructions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    precautions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    stop_conditions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    eligibility_rules: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    reviewer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'under_review', 'approved', 'retired')",
            name="valid_activity_status",
        ),
        CheckConstraint(
            "intensity IN ('very_light', 'light', 'moderate')",
            name="valid_activity_intensity",
        ),
        CheckConstraint(
            "status != 'approved' OR "
            "(reviewer IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="approved_activity_has_reviewer",
        ),
        Index("ix_activities_eligibility", "status", "locale", "category"),
    )


class ActivityMedia(Base, TimestampMixin):
    __tablename__ = "activity_media"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    activity_id: Mapped[str] = mapped_column(
        ForeignKey("activities.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    media_type: Mapped[str] = mapped_column(String(30), nullable=False)
    media_url: Mapped[str] = mapped_column(Text, nullable=False)
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    alt_text: Mapped[str] = mapped_column(Text, nullable=False)
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="draft"
    )
    reviewer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    display_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )

    __table_args__ = (
        CheckConstraint(
            "media_type IN ('image', 'video', 'animation')",
            name="valid_activity_media_type",
        ),
        CheckConstraint(
            "review_status IN ('draft', 'approved', 'retired')",
            name="valid_activity_media_status",
        ),
        CheckConstraint(
            "review_status != 'approved' OR "
            "(reviewer IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="approved_activity_media_has_reviewer",
        ),
        Index(
            "ix_activity_media_approval_order",
            "activity_id",
            "review_status",
            "display_order",
        ),
    )


class ActivityInteraction(Base):
    __tablename__ = "activity_interactions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    activity_id: Mapped[str] = mapped_column(
        ForeignKey("activities.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    activity_version: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "action IN ('shown', 'accepted', 'later', 'declined', "
            "'started', 'completed', 'stopped')",
            name="valid_activity_action",
        ),
        Index(
            "ix_activity_interactions_user_action_created",
            "user_id",
            "action",
            "created_at",
        ),
    )


class GameSessionRecord(Base, TimestampMixin):
    __tablename__ = "game_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # None for a game started from the Games page rather than inside a chat.
    conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    game_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    game_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active"
    )
    state: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'paused', 'completed', 'cancelled')",
            name="valid_game_session_status",
        ),
        Index(
            "ix_game_sessions_user_status_updated",
            "user_id",
            "status",
            "updated_at",
        ),
    )


class CommunityGroup(Base, TimestampMixin):
    """A real group run by another organization, listed on "Find a group".

    Reviewed like knowledge resources: only ``approved`` groups that are not
    past ``review_due_at`` are shown (backend/community).
    """
    __tablename__ = "community_groups"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    external_id: Mapped[str] = mapped_column(
        String(150), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    organization: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    # "in_person", "phone", "online", "forum" (backend/community/models.py)
    formats: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    topics: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    cost: Mapped[str] = mapped_column(String(20), nullable=False)
    how_to_join: Mapped[str] = mapped_column(Text, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    website: Mapped[str] = mapped_column(Text, nullable=False)
    area: Mapped[str] = mapped_column(String(300), nullable=False)
    hours: Mapped[str | None] = mapped_column(String(300), nullable=True)
    eligibility: Mapped[str | None] = mapped_column(String(300), nullable=True)
    locale: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), index=True, nullable=False, default="draft"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    group_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'under_review', 'approved', 'retired')",
            name="valid_community_group_status",
        ),
        CheckConstraint(
            "cost IN ('free', 'low_cost', 'varies')",
            name="valid_community_group_cost",
        ),
    )


class Reminder(Base, TimestampMixin):
    """Something the user asked to be reminded of (backend/reminders).

    ``time_of_day`` is wall-clock time in ``timezone``, so "8:00 every
    morning" stays 8:00 across daylight-saving changes; ``next_due_at`` is
    that moment in UTC, advanced by the dispatcher each time it fires.
    """

    __tablename__ = "reminders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="custom")
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    repeat: Mapped[str] = mapped_column(String(10), nullable=False, default="none")
    # Weekly reminders: 0 = Monday ... 6 = Sunday.
    days_of_week: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    # "HH:MM", local to ``timezone``.
    time_of_day: Mapped[str] = mapped_column(String(5), nullable=False)
    # Local midnight of the first day the reminder may fire, in UTC.
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # IANA name from the browser ("America/New_York").
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    # NULL while paused, or once a one-off reminder has fired.
    next_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    # "settings_form", or "chat" when the user confirmed a proposal from a reply.
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="settings_form")

    __table_args__ = (
        CheckConstraint(
            "kind IN ('appointment', 'medication', 'activity', 'check_in', 'custom')",
            name="valid_reminder_kind",
        ),
        CheckConstraint(
            "repeat IN ('none', 'daily', 'weekly')",
            name="valid_reminder_repeat",
        ),
        CheckConstraint(
            "status IN ('active', 'paused', 'done', 'deleted')",
            name="valid_reminder_status",
        ),
        CheckConstraint(
            "source IN ('settings_form', 'chat')",
            name="valid_reminder_source",
        ),
    )


class ReminderDelivery(Base):
    """One time a reminder was shown (or missed), and what the user did.

    ``sent_at`` is NULL while a snoozed reminder waits to be shown again.
    ``follow_ups`` counts the one gentle repeat of an unanswered reminder;
    after that the delivery is closed as ``missed`` (no nagging).
    """

    __tablename__ = "reminder_deliveries"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    reminder_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reminders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    response: Mapped[str] = mapped_column(String(20), nullable=False, default="none")
    responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    follow_ups: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Web pushes considered for this delivery: 1 once it was shown, 2 once its
    # follow-up was. Never more than ``1 + follow_ups`` (reminders/push.py).
    pushes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (
        CheckConstraint(
            "response IN ('done', 'snoozed', 'skipped', 'missed', 'none')",
            name="valid_reminder_response",
        ),
        Index("ix_reminder_deliveries_response_due", "response", "due_at"),
    )


class PushSubscription(Base):
    """A browser's Web Push subscription (Reminders page switch), so due
    reminders reach the device while the app is closed. ``endpoint`` is the
    push service URL; ``p256dh`` and ``auth`` encrypt the payload."""

    __tablename__ = "push_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    endpoint: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    p256dh: Mapped[str] = mapped_column(String(255), nullable=False)
    auth: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AppFeedback(Base):
    """A problem or suggestion the user sent from the Send feedback page
    (backend/feedback), for the people who build the app.

    Kept when a guest's data is cleaned up or a user is deleted: ``user_id``
    becomes NULL, so the report stays readable without saying who sent it.
    """

    __tablename__ = "app_feedback"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    # "problem" or "suggestion".
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    # Which part of the app it is about (APP_FEEDBACK_AREAS); NULL: not said.
    area: Mapped[str | None] = mapped_column(String(40), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # The browser's User-Agent, for reproducing a problem.
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("kind IN ('problem', 'suggestion')", name="valid_app_feedback_kind"),
        Index("ix_app_feedback_created", "created_at"),
    )


class AppFeedbackImage(Base):
    """A picture or screenshot sent with an AppFeedback report.

    The browser redraws each picture before sending it (frontend-next/lib/images.ts),
    which drops its metadata (camera, location) and shrinks large ones; the
    server accepts only PNG and JPEG and checks the file's own signature.
    """

    __tablename__ = "app_feedback_images"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    feedback_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_feedback.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # Order the user added them in, from 0.
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_type: Mapped[str] = mapped_column(String(20), nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "content_type IN ('image/png', 'image/jpeg')",
            name="valid_app_feedback_image_type",
        ),
    )


class SignInEvent(Base):
    """One step of a sign-in choice, for counting how people start
    (python -m backend.auth.report): the Welcome screen shown, "Start without
    signing in" chosen, a sign-in started or finished.

    Holds no user id, email or name, so it outlives guest cleanup and the
    login flow itself (deleted a day after it expires) and says nothing about
    who. ``flow_id`` ties a finished sign-in to its start.
    """

    __tablename__ = "sign_in_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # SIGN_IN_EVENTS in backend/auth/events.py.
    event: Mapped[str] = mapped_column(String(30), nullable=False)
    # "welcome" (before setup), "account" (the Account page) or "hint" (Account,
    # reached from the note after a guest's first save; components/AccountHint).
    source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    flow_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # For a finished sign-in: whether the account existed already.
    returning_account: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "event IN ('welcome_shown', 'welcome_guest', 'sign_in_started', 'sign_in_completed')",
            name="valid_sign_in_event",
        ),
        CheckConstraint(
            "source IS NULL OR source IN ('welcome', 'account', 'hint')",
            name="valid_sign_in_event_source",
        ),
        Index("ix_sign_in_events_created", "created_at"),
    )


class ModelCall(Base):
    """How one model request went (backend/llm/router.py ModelCallSummary),
    for python -m backend.llm.report: which model and API key answered,
    after how many tries, and how long it took.

    No prompt, reply or user: only the task ("chat_response", ...), the
    outcome and timings. Kept for MODEL_CALL_RETENTION_DAYS (auth/cleanup.py).
    """

    __tablename__ = "model_calls"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    task: Mapped[str] = mapped_column(String(40), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    # The provider ("gemini", "gemini_2": one per API key) and model that
    # answered, or the last one tried; NULL when none was tried.
    provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    first_route: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    key_switch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    model_switch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # The first failed try's HTTP status (429, 503, 504 for a timeout).
    error_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "outcome IN ('ok', 'failed', 'rejected', 'invalid_output', 'cancelled')",
            name="valid_model_call_outcome",
        ),
        Index("ix_model_calls_created", "created_at"),
    )


class QuestionnaireResponse(Base):
    """One completed wellbeing questionnaire (backend/wellbeing): the answers
    and their score, kept only for the user, who can see and delete them on
    the Wellbeing check-ins page. Never sent to the model or shown to anyone
    else. Removed with the user by the cascade on users.id; a guest's move to
    their account in AuthRepository.merge_guest_into_account.
    """

    __tablename__ = "questionnaire_responses"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # A key of backend/wellbeing/questionnaires.py QUESTIONNAIRES ("phq4", ...).
    questionnaire: Mapped[str] = mapped_column(String(20), nullable=False)
    # One value per item, in order.
    answers: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    subscores: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict)
    band: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_questionnaire_responses_user_kind_created", "user_id", "questionnaire", "created_at"),
    )


class MoodCheckIn(Base):
    """One Mood check-in (backend/mood/check_ins.py): how the user said they
    feel, and an optional note in their own words. Kept only for the user,
    who sees and can forget each one on Your mood. Saved because they chose
    to check in, so it is kept whether Mood tracking is on or off, like the
    questionnaires. Removed with the user by the cascade on users.id; a
    guest's move to their account in AuthRepository.merge_guest_into_account.
    """

    __tablename__ = "mood_check_ins"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # One of backend/mood/check_ins.py FEELINGS.
    feeling: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "feeling IN ('happy', 'okay', 'tired', 'worried', 'sad', 'lonely')",
            name="valid_mood_check_in_feeling",
        ),
        Index("ix_mood_check_ins_user_created", "user_id", "created_at"),
    )


class UserPhoto(Base):
    """One photo in the user's Photo album (backend/photos/routes.py): the
    picture (PNG or JPEG, redrawn by the browser without its metadata), a
    title, and if they like when it was taken and its story. Shown only to
    the user. The picture is never sent to the model; its words are, only in
    a conversation the user starts with "Talk about this photo". Removed with the user by the cascade
    on users.id; a guest's move to their account in
    AuthRepository.merge_guest_into_account.
    """

    __tablename__ = "user_photos"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    # Free text, as people remember it: "Summer 1975", "Mum's 80th".
    taken: Mapped[str | None] = mapped_column(String(60), nullable=True)
    story: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_type: Mapped[str] = mapped_column(String(20), nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_user_photos_user_created", "user_id", "created_at"),
    )
