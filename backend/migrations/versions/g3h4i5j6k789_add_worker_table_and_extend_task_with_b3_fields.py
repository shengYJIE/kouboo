"""add worker table and extend task with b3 fields

Revision ID: g3h4i5j6k789
Revises: f9a5b6c7d890
Create Date: 2026-08-05 16:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'g3h4i5j6k789'
down_revision: Union[str, None] = 'f9a5b6c7d890'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 创建 workers 表
    op.create_table(
        'workers',
        sa.Column('worker_id', sa.String(length=255), nullable=False),
        sa.Column('capabilities_json', sa.Text(), nullable=False),
        sa.Column('model_versions_json', sa.Text(), nullable=False),
        sa.Column('available_vram_mib', sa.Integer(), nullable=False),
        sa.Column('max_concurrency', sa.Integer(), nullable=False),
        sa.Column('active_tasks', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('worker_id')
    )
    op.create_index(op.f('ix_workers_last_seen_at'), 'workers', ['last_seen_at'], unique=False)

    # 扩展 tasks 表 - 添加 B3 字段
    op.add_column('tasks', sa.Column('required_capability', sa.String(length=100), nullable=True))
    op.add_column('tasks', sa.Column('required_vram_mib', sa.Integer(), nullable=True))
    op.add_column('tasks', sa.Column('idempotency_key', sa.String(length=255), nullable=True))
    op.add_column('tasks', sa.Column('lease_token', sa.String(length=64), nullable=True))
    op.add_column('tasks', sa.Column('cancel_requested', sa.Boolean(), nullable=False, server_default=sa.false()))

    # 创建索引
    op.create_index(op.f('ix_tasks_required_capability'), 'tasks', ['required_capability'], unique=False)
    op.create_index(op.f('ix_tasks_idempotency_key'), 'tasks', ['idempotency_key'], unique=False)

    # 创建唯一约束（owner_user_id, idempotency_key）
    op.create_index(
        'uq_owner_idempotency',
        'tasks',
        ['owner_user_id', 'idempotency_key'],
        unique=True,
    )

    # 转换现有任务时间字段为 timezone-aware（仅 PostgreSQL）
    # SQLite 的 DateTime 类型没有时区区分，跳过类型转换
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        # PostgreSQL: 将 timestamp 转换为 timestamptz，假设现有数据为 UTC
        op.execute(sa.text(
            "ALTER TABLE tasks "
            "ALTER COLUMN lease_expires_at TYPE TIMESTAMP WITH TIME ZONE "
            "USING lease_expires_at AT TIME ZONE 'UTC'"
        ))
        op.execute(sa.text(
            "ALTER TABLE tasks "
            "ALTER COLUMN started_at TYPE TIMESTAMP WITH TIME ZONE "
            "USING started_at AT TIME ZONE 'UTC'"
        ))
        op.execute(sa.text(
            "ALTER TABLE tasks "
            "ALTER COLUMN completed_at TYPE TIMESTAMP WITH TIME ZONE "
            "USING completed_at AT TIME ZONE 'UTC'"
        ))


def downgrade() -> None:
    # 恢复任务时间字段为 timezone-naive（仅 PostgreSQL）
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        # PostgreSQL: 将 timestamptz 转换回 timestamp，假设转换为 UTC
        op.execute(sa.text(
            "ALTER TABLE tasks "
            "ALTER COLUMN completed_at TYPE TIMESTAMP WITHOUT TIME ZONE "
            "USING completed_at AT TIME ZONE 'UTC'"
        ))
        op.execute(sa.text(
            "ALTER TABLE tasks "
            "ALTER COLUMN started_at TYPE TIMESTAMP WITHOUT TIME ZONE "
            "USING started_at AT TIME ZONE 'UTC'"
        ))
        op.execute(sa.text(
            "ALTER TABLE tasks "
            "ALTER COLUMN lease_expires_at TYPE TIMESTAMP WITHOUT TIME ZONE "
            "USING lease_expires_at AT TIME ZONE 'UTC'"
        ))

    # 移除 tasks 表的约束和字段
    op.drop_index('uq_owner_idempotency', table_name='tasks')
    op.drop_index(op.f('ix_tasks_idempotency_key'), table_name='tasks')
    op.drop_index(op.f('ix_tasks_required_capability'), table_name='tasks')
    op.drop_column('tasks', 'cancel_requested')
    op.drop_column('tasks', 'lease_token')
    op.drop_column('tasks', 'idempotency_key')
    op.drop_column('tasks', 'required_vram_mib')
    op.drop_column('tasks', 'required_capability')

    # 删除 workers 表
    op.drop_index(op.f('ix_workers_last_seen_at'), table_name='workers')
    op.drop_table('workers')
