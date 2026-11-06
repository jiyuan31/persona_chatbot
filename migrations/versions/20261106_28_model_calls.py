"""How each model request went (which model and API key, tries, time), for counting.

Revision ID: 20261106_28
Revises: 20261106_27
"""

import sqlalchemy as sa
from alembic import op


revision = "20261106_28"
down_revision = "20261106_27"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_calls",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("task", sa.String(length=40), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("first_route", sa.Boolean(), nullable=False),
        sa.Column("key_switch", sa.Boolean(), nullable=False),
        sa.Column("model_switch", sa.Boolean(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('ok', 'failed', 'rejected', 'invalid_output', 'cancelled')",
            name=op.f("ck_model_calls_valid_model_call_outcome"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_calls")),
    )
    op.create_index("ix_model_calls_created", "model_calls", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_model_calls_created", table_name="model_calls")
    op.drop_table("model_calls")
