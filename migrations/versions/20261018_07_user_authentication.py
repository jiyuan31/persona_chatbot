"""Add guest and account authentication.

Revision ID: 20261018_07
Revises: 20261011_06
"""

from alembic import op
import sqlalchemy as sa

from backend.database.base import Base
from backend.database import models as _models  # noqa: F401


revision = "20261018_07"
down_revision = "20261011_06"
branch_labels = None
depends_on = None


def _user_columns() -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns("users")}


def upgrade() -> None:
    columns = _user_columns()
    constraints = {
        constraint.get("name")
        for constraint in sa.inspect(op.get_bind()).get_check_constraints("users")
    }
    has_account_type_check = bool(
        {"ck_users_valid_user_account_type", "valid_user_account_type"}
        & constraints
    )
    if (
        "account_type" not in columns
        or "display_name" not in columns
        or "merged_into_user_id" not in columns
        or not has_account_type_check
    ):
        with op.batch_alter_table("users") as batch_op:
            if "account_type" not in columns:
                batch_op.add_column(
                    sa.Column(
                        "account_type",
                        sa.String(length=20),
                        server_default="guest",
                        nullable=False,
                    )
                )
            if "display_name" not in columns:
                batch_op.add_column(
                    sa.Column("display_name", sa.String(length=200), nullable=True)
                )
            if "merged_into_user_id" not in columns:
                batch_op.add_column(
                    sa.Column("merged_into_user_id", sa.String(length=255), nullable=True)
                )
                batch_op.create_foreign_key(
                    "fk_users_merged_into_user_id_users",
                    "users",
                    ["merged_into_user_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
            if not has_account_type_check:
                batch_op.create_check_constraint(
                    "ck_users_valid_user_account_type",
                    "account_type IN ('guest', 'account')",
                )

    bind = op.get_bind()
    for table_name in (
        "auth_sessions",
        "auth_rate_limits",
        "external_identities",
        "login_flows",
    ):
        Base.metadata.tables[table_name].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for table_name in (
        "login_flows",
        "external_identities",
        "auth_rate_limits",
        "auth_sessions",
    ):
        Base.metadata.tables[table_name].drop(bind=bind, checkfirst=True)

    columns = _user_columns()
    if {"account_type", "display_name", "merged_into_user_id"} & columns:
        check = next(
            (
                constraint.get("name")
                for constraint in sa.inspect(bind).get_check_constraints("users")
                if constraint.get("name")
                in {
                    "ck_users_valid_user_account_type",
                    "valid_user_account_type",
                }
            ),
            None,
        )
        with op.batch_alter_table("users") as batch_op:
            if check is not None:
                batch_op.drop_constraint(
                    check,
                    type_="check",
                )
            if "merged_into_user_id" in columns:
                batch_op.drop_column("merged_into_user_id")
            if "display_name" in columns:
                batch_op.drop_column("display_name")
            if "account_type" in columns:
                batch_op.drop_column("account_type")
