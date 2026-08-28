"""Worker 模型 - GPU Worker 注册和状态跟踪"""
from sqlalchemy import Boolean, Integer, String, Text, DateTime, true
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime

from app.db.base import Base, TimestampMixin


class Worker(Base, TimestampMixin):
    """Worker 表 - 跟踪 GPU Worker 能力和并发状态"""
    __tablename__ = "workers"

    worker_id: Mapped[str] = mapped_column(
        String(255),
        primary_key=True,
        nullable=False
    )

    # JSON 序列化的能力和模型版本
    capabilities_json: Mapped[str] = mapped_column(Text, nullable=False)  # ["video_generation", ...]
    model_versions_json: Mapped[str] = mapped_column(Text, nullable=False)  # {"stable_diffusion": "2.1", ...}

    # 资源限制
    available_vram_mib: Mapped[int] = mapped_column(Integer, nullable=False)
    max_concurrency: Mapped[int] = mapped_column(Integer, nullable=False)
    active_tasks: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    # 启用状态
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())

    # 最后活跃时间
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
