"""add accounts.account_type (current / savings)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11

Existing accounts become 'current'. SQLite cannot add a CHECK constraint to an
existing table, so batch mode rebuilds the table (copy -> drop -> rename).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("accounts") as batch:
        batch.add_column(
            sa.Column(
                "account_type", sa.String(20), nullable=False, server_default="current"
            )
        )
        batch.create_check_constraint(
            op.f("ck_accounts_account_type"), "account_type IN ('current', 'savings')"
        )


def downgrade() -> None:
    with op.batch_alter_table("accounts") as batch:
        batch.drop_constraint(op.f("ck_accounts_account_type"), type_="check")
        batch.drop_column("account_type")
