"""Asset 模型 - 用户上传的资源（音频、图片、视频）"""
from sqlalchemy import Boolean, Enum, ForeignKey, Integer, String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column
import enum

from app.db.base import Base, TimestampMixin


class AssetType(str, enum.Enum):
    """资源类型"""
    AUDIO = "audio"
    IMAGE = "image"
    VIDEO = "video"


class AssetRole(str, enum.Enum):
    """Product meaning of an asset, independent from its media container."""
    SOURCE = "source"
    VOICE = "voice"
    AVATAR = "avatar"
    MATERIAL = "material"
    OUTPUT = "output"


class AssetPreparationStatus(str, enum.Enum):
    """资源准备状态"""
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class Asset(Base, TimestampMixin):
    """资源表 - 存储用户上传的文件元数据"""
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    project_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    is_temporary: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        server_default="0",
    )
    asset_type: Mapped[AssetType] = mapped_column(
        Enum(
            AssetType,
            native_enum=False,
            length=20,
            values_callable=lambda types: [asset_type.value for asset_type in types],
        ),
        nullable=False,
        index=True
    )
    asset_role: Mapped[AssetRole] = mapped_column(
        Enum(
            AssetRole,
            native_enum=False,
            length=20,
            values_callable=lambda roles: [role.value for role in roles],
        ),
        nullable=False,
        index=True,
        default=AssetRole.MATERIAL,
        server_default=AssetRole.MATERIAL.value,
    )
    library_sequence: Mapped[int | None] = mapped_column(Integer, nullable=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    s3_key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True, index=True)
    mime_type: Mapped[str] = mapped_column(String(127), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="0")
    status: Mapped[AssetPreparationStatus] = mapped_column(
        Enum(
            AssetPreparationStatus,
            native_enum=False,
            length=20,
            values_callable=lambda statuses: [status.value for status in statuses],
        ),
        nullable=False,
        index=True,
        default=AssetPreparationStatus.READY,
        server_default=AssetPreparationStatus.READY.value,
    )
    preview_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    validation_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    voice_reference_text: Mapped[str | None] = mapped_column(Text, nullable=True)
