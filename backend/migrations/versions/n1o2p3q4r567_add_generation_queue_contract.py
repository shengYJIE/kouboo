"""add generation queue contract

Revision ID: n1o2p3q4r567
Revises: m0n1o2p3q456
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "n1o2p3q4r567"
down_revision: Union[str, None] = "m0n1o2p3q456"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.add_column(
            sa.Column(
                "original_queued_at",
                sa.DateTime(timezone=True),
                nullable=True,
            )
        )
        batch.add_column(sa.Column("stage", sa.String(length=32), nullable=True))
        batch.add_column(
            sa.Column(
                "stage_progress",
                sa.Integer(),
                server_default="0",
                nullable=False,
            )
        )

    op.execute(
        "UPDATE tasks SET original_queued_at = created_at "
        "WHERE original_queued_at IS NULL"
    )
    with op.batch_alter_table("tasks") as batch:
        batch.alter_column("original_queued_at", nullable=False)
        batch.create_check_constraint(
            "ck_tasks_stage_progress_range",
            "stage_progress BETWEEN 0 AND 100",
        )

    pending = sa.text(
        "required_capability = 'video_generation' AND status = 'PENDING'"
    )
    active = sa.text(
        "required_capability = 'video_generation' "
        "AND status IN ('PENDING', 'PROCESSING')"
    )
    op.create_index(
        "ix_tasks_generation_fifo",
        "tasks",
        ["original_queued_at", "id"],
        unique=False,
        postgresql_where=pending,
        sqlite_where=pending,
    )
    op.create_index(
        "ix_tasks_generation_owner_active",
        "tasks",
        ["owner_user_id", "status"],
        unique=False,
        postgresql_where=active,
        sqlite_where=active,
    )


def downgrade() -> None:
    op.drop_index("ix_tasks_generation_owner_active", table_name="tasks")
    op.drop_index("ix_tasks_generation_fifo", table_name="tasks")
    with op.batch_alter_table("tasks") as batch:
        batch.drop_constraint("ck_tasks_stage_progress_range", type_="check")
        batch.drop_column("stage_progress")
        batch.drop_column("stage")
        batch.drop_column("original_queued_at")
