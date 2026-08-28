"""fix legacy timestamp defaults

Revision ID: i6j7k8l9m012
Revises: h5i6j7k8l901
Create Date: 2026-08-07 11:10:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "i6j7k8l9m012"
down_revision: Union[str, None] = "h5i6j7k8l901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ("assets", "tasks", "scripts")
_COLUMNS = ("created_at", "updated_at")


def _batch_defaults(default: sa.TextClause | None) -> None:
    for table in _TABLES:
        with op.batch_alter_table(table) as batch:
            for column in _COLUMNS:
                batch.alter_column(
                    column,
                    existing_type=sa.DateTime(),
                    type_=sa.DateTime(timezone=True),
                    existing_nullable=False,
                    server_default=default,
                )


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        _batch_defaults(sa.text("CURRENT_TIMESTAMP"))
        return

    for table in _TABLES:
        for column in _COLUMNS:
            op.execute(
                sa.text(
                    f'ALTER TABLE "{table}" ALTER COLUMN "{column}" '
                    f"TYPE TIMESTAMP WITH TIME ZONE USING \"{column}\" AT TIME ZONE 'UTC'"
                )
            )
            op.execute(
                sa.text(
                    f'ALTER TABLE "{table}" ALTER COLUMN "{column}" '
                    "SET DEFAULT CURRENT_TIMESTAMP"
                )
            )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        _batch_defaults(None)
        return

    for table in _TABLES:
        for column in _COLUMNS:
            op.execute(
                sa.text(
                    f'ALTER TABLE "{table}" ALTER COLUMN "{column}" DROP DEFAULT'
                )
            )
            op.execute(
                sa.text(
                    f'ALTER TABLE "{table}" ALTER COLUMN "{column}" '
                    f"TYPE TIMESTAMP WITHOUT TIME ZONE USING \"{column}\" AT TIME ZONE 'UTC'"
                )
            )
