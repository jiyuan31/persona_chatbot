"""Where sign-ins start, and the Welcome screen's choices, for counting.

Revision ID: 20261106_27
Revises: 20261104_26
"""

import sqlalchemy as sa
from alembic import op


revision = "20261106_27"
down_revision = "20261104_26"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("login_flows", sa.Column("source", sa.String(length=20), nullable=True))
    op.create_table(
        "sign_in_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event", sa.String(length=30), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=True),
        sa.Column("flow_id", sa.UUID(), nullable=True),
        sa.Column("returning_account", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "event IN ('welcome_shown', 'welcome_guest', 'sign_in_started', 'sign_in_completed')",
            name=op.f("ck_sign_in_events_valid_sign_in_event"),
        ),
        sa.CheckConstraint(
            "source IS NULL OR source IN ('welcome', 'account', 'hint')",
            name=op.f("ck_sign_in_events_valid_sign_in_event_source"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sign_in_events")),
    )
    op.create_index("ix_sign_in_events_created", "sign_in_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_sign_in_events_created", table_name="sign_in_events")
    op.drop_table("sign_in_events")
    op.drop_column("login_flows", "source")
