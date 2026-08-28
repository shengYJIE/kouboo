"""add asset roles

Revision ID: j7k8l9m0n123
Revises: i6j7k8l9m012
Create Date: 2026-08-10 23:25:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "j7k8l9m0n123"
down_revision: Union[str, None] = "i6j7k8l9m012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("assets") as batch:
        batch.add_column(
            sa.Column(
                "asset_role",
                sa.String(length=20),
                nullable=False,
                server_default="material",
            )
        )
        batch.create_index("ix_assets_asset_role", ["asset_role"])


def downgrade() -> None:
    with op.batch_alter_table("assets") as batch:
        batch.drop_index("ix_assets_asset_role")
        batch.drop_column("asset_role")
