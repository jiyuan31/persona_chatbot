"""Reminders (appointments, medication times, activities, daily check-in).

Revision ID: 20261101_23
Revises: 20261031_22
"""

import sqlalchemy as sa
from alembic import op


revision = "20261101_23"
down_revision = "20261031_22"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reminders",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("repeat", sa.String(length=10), nullable=False),
        sa.Column("days_of_week", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("time_of_day", sa.String(length=5), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("next_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "kind IN ('appointment', 'medication', 'activity', 'check_in', 'custom')",
            name=op.f("ck_reminders_valid_reminder_kind"),
        ),
        sa.CheckConstraint(
            "repeat IN ('none', 'daily', 'weekly')",
            name=op.f("ck_reminders_valid_reminder_repeat"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'paused', 'done', 'deleted')",
            name=op.f("ck_reminders_valid_reminder_status"),
        ),
        sa.CheckConstraint(
            "source IN ('settings_form', 'chat')",
            name=op.f("ck_reminders_valid_reminder_source"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_reminders_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminders")),
    )
    op.create_index(op.f("ix_reminders_user_id"), "reminders", ["user_id"])
    op.create_index(op.f("ix_reminders_next_due_at"), "reminders", ["next_due_at"])
    op.create_table(
        "reminder_deliveries",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("reminder_id", sa.UUID(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("response", sa.String(length=20), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("follow_ups", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint(
            "response IN ('done', 'snoozed', 'skipped', 'missed', 'none')",
            name=op.f("ck_reminder_deliveries_valid_reminder_response"),
        ),
        sa.ForeignKeyConstraint(
            ["reminder_id"],
            ["reminders.id"],
            name=op.f("fk_reminder_deliveries_reminder_id_reminders"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminder_deliveries")),
    )
    op.create_index(
        op.f("ix_reminder_deliveries_reminder_id"),
        "reminder_deliveries",
        ["reminder_id"],
    )
    op.create_index(
        "ix_reminder_deliveries_response_due",
        "reminder_deliveries",
        ["response", "due_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_reminder_deliveries_response_due", table_name="reminder_deliveries")
    op.drop_index(op.f("ix_reminder_deliveries_reminder_id"), table_name="reminder_deliveries")
    op.drop_table("reminder_deliveries")
    op.drop_index(op.f("ix_reminders_next_due_at"), table_name="reminders")
    op.drop_index(op.f("ix_reminders_user_id"), table_name="reminders")
    op.drop_table("reminders")
