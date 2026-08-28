"""Task 模型 - 视频生成任务状态机"""
from sqlalchemy import Boolean, Enum, ForeignKey, Integer, String, Text, DateTime, UniqueConstraint, false, func
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime, timezone
import enum

from app.db.base import Base, TimestampMixin


class TaskStatus(str, enum.Enum):
    """任务状态"""
    PENDING = "pending"          # 等待处理
    PROCESSING = "processing"    # 处理中
    COMPLETED = "completed"      # 已完成
    FAILED = "failed"           # 失败
    CANCELLED = "cancelled"      # 已取消


class TaskType(str, enum.Enum):
    """任务类型"""
    VIDEO_GENERATION = "video_generation"  # 视频生成


class Task(Base, TimestampMixin):
    """任务表 - 支持状态机和租约机制"""
    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint('owner_user_id', 'idempotency_key', name='uq_owner_idempotency'),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    task_type: Mapped[TaskType] = mapped_column(
        Enum(TaskType, native_enum=False, length=50),
        nullable=False,
        index=True
    )
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus, native_enum=False, length=20),
        nullable=False,
        index=True,
        server_default="pending"
    )

    # B3: 调度约束
    required_capability: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    required_vram_mib: Mapped[int | None] = mapped_column(Integer, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)

    # 租约字段
    worker_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())

    # 任务输入输出
    input_data: Mapped[str] = mapped_column(Text, nullable=False)  # JSON
    output_data: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 进度和重试
    progress: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")  # 0-100
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    # 商业生成队列合同
    original_queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
    stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    stage_progress: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
    )

    # 完成时间
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def queued_at(self) -> datetime:
        """API name for the immutable original queue timestamp."""
        return self.original_queued_at

    def is_lease_expired(self) -> bool:
        """检查租约是否过期"""
        if not self.lease_expires_at:
            return True
        return datetime.now(timezone.utc) > self.lease_expires_at.replace(tzinfo=timezone.utc)

    def can_be_claimed(self) -> bool:
        """检查任务是否可被认领"""
        if self.status != TaskStatus.PENDING:
            return False
        return True

    def can_be_reclaimed(self) -> bool:
        """检查任务是否可被重新认领（租约过期）"""
        if self.status != TaskStatus.PROCESSING:
            return False
        return self.is_lease_expired()
