"""Merge the caregiver answer "Both" into "Me and someone I care for".

"Who are you looking for support for?" offered "Someone I care for" and
"Both", which the app treated alike everywhere: caregivers get support for
themselves too. The question now offers "Just me" and "Me and someone I
care for" (value "caregiver"), and saved "both" answers become "caregiver".
The backend also reads an old "both" as "caregiver"
(backend/user_profile/definition.py, RETIRED_CHOICES).

Revision ID: 20261117_29
Revises: 20261106_28
"""

import sqlalchemy as sa
from alembic import op


revision = "20261117_29"
down_revision = "20261106_28"
branch_labels = None
depends_on = None


def upgrade() -> None:
    profiles = sa.table(
        "user_profiles",
        sa.column("id", sa.UUID()),
        sa.column("values", sa.JSON()),
    )
    connection = op.get_bind()
    # In Python rather than SQL JSON functions, which differ between SQLite
    # and PostgreSQL. Only the answer changes; version and updated_at stay.
    for row in connection.execute(sa.select(profiles.c.id, profiles.c["values"])).all():
        values = dict(row[1] or {})
        if values.get("caregiver_role") != "both":
            continue
        values["caregiver_role"] = "caregiver"
        connection.execute(
            profiles.update().where(profiles.c.id == row[0]).values({profiles.c["values"]: values})
        )


def downgrade() -> None:
    # Which answers were "both" is not recorded; "caregiver" means the same.
    pass
