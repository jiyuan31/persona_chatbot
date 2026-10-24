"""Allow the 'processing' login-flow status.

The OIDC callback reserves a flow as 'processing' while it exchanges the
code, and the model allows it, but the table's CHECK constraint did not,
so every sign-in failed at the callback.

Revision ID: 20261019_11
Revises: 20261019_10
"""

import sqlalchemy as sa
from alembic import op


revision = "20261019_11"
down_revision = "20261019_10"
branch_labels = None
depends_on = None

CK_NAME = "ck_login_flows_valid_login_flow_status"
NEW_RULE = "status IN ('pending', 'processing', 'completed', 'failed', 'expired')"
OLD_RULE = "status IN ('pending', 'completed', 'failed', 'expired')"


def _status_check_names() -> list[str]:
    inspector = sa.inspect(op.get_bind())
    return [
        check["name"]
        for check in inspector.get_check_constraints("login_flows")
        if check.get("name") and "status" in (check.get("sqltext") or "")
    ]


def _replace_status_check(rule: str) -> None:
    status_checks = _status_check_names()
    # Batch mode: plain ALTERs on PostgreSQL, a table copy on SQLite.
    with op.batch_alter_table("login_flows") as batch_op:
        for name in status_checks:
            batch_op.drop_constraint(op.f(name), type_="check")
        batch_op.create_check_constraint(op.f(CK_NAME), rule)


def upgrade() -> None:
    _replace_status_check(NEW_RULE)


def downgrade() -> None:
    op.execute("UPDATE login_flows SET status = 'failed' WHERE status = 'processing'")
    _replace_status_check(OLD_RULE)
