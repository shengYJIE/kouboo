"""项目、句子和句子版本模型"""
from datetime import datetime
from sqlalchemy import String, Text, Integer, ForeignKey, DateTime, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin


class Project(Base, TimestampMixin):
    """项目表"""
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    config_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    config_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    output_asset_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("assets.id", ondelete="SET NULL"),
        nullable=True
    )
    output_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True
    )
    cleanup_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0"
    )
    cleanup_last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )
    cleanup_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True
    )


class Sentence(Base, TimestampMixin):
    """句子表"""
    __tablename__ = "sentences"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    emotion: Mapped[str] = mapped_column(String(32), nullable=False, default="neutral", server_default="neutral")
    text_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    audio_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    lipsync_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    render_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (
        UniqueConstraint('project_id', 'position', name='uq_sentence_project_position'),
    )

    def activate_text(self, new_text: str, emotion: str | None = None):
        """
        更新文本并递增 text_version，重置下游版本号。
        此方法应通过 service/API 调用，以确保创建 SentenceVersion 审计记录。
        """
        self.text = new_text
        if emotion is not None:
            self.emotion = emotion
        self.text_version += 1
        self.audio_version = 0
        self.lipsync_version = 0
        self.render_version = 0


class SentenceVersion(Base, TimestampMixin):
    """句子版本审计表"""
    __tablename__ = "sentence_versions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    sentence_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sentences.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    emotion: Mapped[str] = mapped_column(String(32), nullable=False)

    __table_args__ = (
        UniqueConstraint('sentence_id', 'version', name='uq_sentence_version'),
    )
