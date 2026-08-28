"""add project temporary asset fields

Revision ID: l9m0n1o2p345
Revises: k8l9m0n1o234
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "l9m0n1o2p345"
down_revision: Union[str, None] = "k8l9m0n1o234"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("assets") as batch:
        batch.add_column(sa.Column("project_id", sa.Integer(), nullable=True))
        batch.add_column(
            sa.Column(
                "is_temporary",
                sa.Boolean(),
                server_default=sa.false(),
                nullable=False,
            )
        )
        batch.create_foreign_key(
            "fk_assets_project_id_projects",
            "projects",
            ["project_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_index(op.f("ix_assets_project_id"), "assets", ["project_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_assets_project_id"), table_name="assets")
    with op.batch_alter_table("assets") as batch:
        batch.drop_constraint("fk_assets_project_id_projects", type_="foreignkey")
        batch.drop_column("is_temporary")
        batch.drop_column("project_id")
