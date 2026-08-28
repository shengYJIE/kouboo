"""add asset preparation fields

Revision ID: k8l9m0n1o234
Revises: j7k8l9m0n123
Create Date: 2026-08-11 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'k8l9m0n1o234'
down_revision: Union[str, None] = 'j7k8l9m0n123'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The legacy ORM stored enum member names; the new model stores public values.
    op.execute("UPDATE assets SET asset_type = lower(asset_type)")

    # Add status column with default 'ready' for existing rows
    op.add_column('assets', sa.Column('status', sa.String(length=20), nullable=False, server_default='ready'))
    op.create_index(op.f('ix_assets_status'), 'assets', ['status'], unique=False)

    # Add preview_object_key column (nullable)
    op.add_column('assets', sa.Column('preview_object_key', sa.String(length=512), nullable=True))

    # Add validation_result column (nullable JSON)
    op.add_column('assets', sa.Column('validation_result', sa.JSON(), nullable=True))

    # Add voice_reference_text column (nullable text)
    op.add_column('assets', sa.Column('voice_reference_text', sa.Text(), nullable=True))


def downgrade() -> None:
    # Drop columns in reverse order
    op.drop_column('assets', 'voice_reference_text')
    op.drop_column('assets', 'validation_result')
    op.drop_column('assets', 'preview_object_key')
    op.drop_index(op.f('ix_assets_status'), table_name='assets')
    op.drop_column('assets', 'status')
    op.execute("UPDATE assets SET asset_type = upper(asset_type)")
