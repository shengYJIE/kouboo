"""add project cleanup fields

Revision ID: h5i6j7k8l901
Revises: g3h4i5j6k789
Create Date: 2026-08-06 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'h5i6j7k8l901'
down_revision: Union[str, None] = 'g3h4i5j6k789'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add cleanup fields to projects table
    op.add_column('projects', sa.Column('cleanup_attempts', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('projects', sa.Column('cleanup_last_error', sa.Text(), nullable=True))
    op.add_column('projects', sa.Column('cleanup_retry_at', sa.DateTime(timezone=True), nullable=True))

    # Create index on cleanup_retry_at for efficient retry selection
    op.create_index(op.f('ix_projects_cleanup_retry_at'), 'projects', ['cleanup_retry_at'], unique=False)


def downgrade() -> None:
    # Remove index and columns
    op.drop_index(op.f('ix_projects_cleanup_retry_at'), table_name='projects')
    op.drop_column('projects', 'cleanup_retry_at')
    op.drop_column('projects', 'cleanup_last_error')
    op.drop_column('projects', 'cleanup_attempts')
