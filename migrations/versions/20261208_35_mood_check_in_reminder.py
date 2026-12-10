"""The daily check-in reminder becomes the Mood check-in's reminder.

It opened a new chat; it now opens the Mood check-in, and its saved title,
which reminders and notifications show, is renamed to match.

Revision ID: 20261208_35
Revises: 20261208_34
"""

import sqlalchemy as sa
from alembic import op


revision = "20261208_35"
down_revision = "20261208_34"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text("UPDATE reminders SET title = 'Mood check-in' WHERE kind = 'check_in' AND title = 'Daily check-in'")
    )


def downgrade() -> None:
    op.execute(
        sa.text("UPDATE reminders SET title = 'Daily check-in' WHERE kind = 'check_in' AND title = 'Mood check-in'")
    )
