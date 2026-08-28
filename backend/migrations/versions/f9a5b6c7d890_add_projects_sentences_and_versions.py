"""add projects sentences and versions

Revision ID: f9a5b6c7d890
Revises: e8f3g4h9c567
Create Date: 2026-08-05 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f9a5b6c7d890'
down_revision: Union[str, None] = 'e8f3g4h9c567'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 创建 projects 表
    op.create_table(
        'projects',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_user_id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('config_json', sa.Text(), nullable=False, server_default='{}'),
        sa.Column('config_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('output_asset_id', sa.Integer(), nullable=True),
        sa.Column('output_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['owner_user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['output_asset_id'], ['assets.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_projects_owner_user_id'), 'projects', ['owner_user_id'], unique=False)
    op.create_index(op.f('ix_projects_output_expires_at'), 'projects', ['output_expires_at'], unique=False)

    # 创建 sentences 表
    op.create_table(
        'sentences',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('emotion', sa.String(length=32), nullable=False, server_default='neutral'),
        sa.Column('text_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('audio_version', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('lipsync_version', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('render_version', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'position', name='uq_sentence_project_position')
    )
    op.create_index(op.f('ix_sentences_project_id'), 'sentences', ['project_id'], unique=False)

    # 创建 sentence_versions 表
    op.create_table(
        'sentence_versions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('sentence_id', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('emotion', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['sentence_id'], ['sentences.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('sentence_id', 'version', name='uq_sentence_version')
    )
    op.create_index(op.f('ix_sentence_versions_sentence_id'), 'sentence_versions', ['sentence_id'], unique=False)


def downgrade() -> None:
    # 删除 sentence_versions 表
    op.drop_index(op.f('ix_sentence_versions_sentence_id'), table_name='sentence_versions')
    op.drop_table('sentence_versions')

    # 删除 sentences 表
    op.drop_index(op.f('ix_sentences_project_id'), table_name='sentences')
    op.drop_table('sentences')

    # 删除 projects 表
    op.drop_index(op.f('ix_projects_output_expires_at'), table_name='projects')
    op.drop_index(op.f('ix_projects_owner_user_id'), table_name='projects')
    op.drop_table('projects')
