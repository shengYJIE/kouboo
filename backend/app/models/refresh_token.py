"""刷新令牌模型"""
from datetime import datetime
from sqlalchemy import String, Integer, ForeignKey, Index, Boolean, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin


class RefreshToken(Base, TimestampMixin):
    """刷新令牌表（可撤销）"""
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    owner_user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="0")

    __table_args__ = (
        Index("ix_refresh_tokens_owner_active", "owner_user_id", "revoked"),
    )
