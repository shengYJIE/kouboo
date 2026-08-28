"""add asset library sequence

Revision ID: m0n1o2p3q456
Revises: l9m0n1o2p345
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "m0n1o2p3q456"
down_revision: Union[str, None] = "l9m0n1o2p345"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("assets") as batch:
        batch.add_column(sa.Column("library_sequence", sa.Integer(), nullable=True))
    op.create_index(
        "uq_assets_owner_role_library_sequence",
        "assets",
        ["owner_user_id", "asset_role", "library_sequence"],
        unique=True,
        postgresql_where=sa.text("library_sequence IS NOT NULL"),
        sqlite_where=sa.text("library_sequence IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_assets_owner_role_library_sequence", table_name="assets")
    with op.batch_alter_table("assets") as batch:
        batch.drop_column("library_sequence")
