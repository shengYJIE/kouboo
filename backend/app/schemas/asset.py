"""Asset 相关的 Pydantic schemas"""
from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator
from datetime import datetime
from app.models.asset import AssetRole, AssetType, AssetPreparationStatus


class AssetCreateRequest(BaseModel):
    """创建资源请求（预签名 URL）"""
    filename: str = Field(min_length=1, max_length=255)
    asset_type: AssetType
    asset_role: AssetRole = AssetRole.MATERIAL
    mime_type: str = Field(min_length=1, max_length=127)
    size_bytes: int = Field(gt=0, le=1024*1024*1024)  # 最大 1GB
    project_id: int | None = Field(default=None, gt=0)
    temporary: bool = False

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, v: str) -> str:
        # 防止路径遍历
        if ".." in v or "/" in v or "\\" in v:
            raise ValueError("文件名不能包含路径分隔符")
        return v

    @model_validator(mode="after")
    def validate_role_matches_type(self):
        allowed = {
            AssetType.AUDIO: {AssetRole.SOURCE, AssetRole.VOICE, AssetRole.MATERIAL},
            AssetType.VIDEO: {
                AssetRole.SOURCE,
                AssetRole.AVATAR,
                AssetRole.MATERIAL,
                AssetRole.OUTPUT,
            },
            AssetType.IMAGE: {AssetRole.MATERIAL, AssetRole.OUTPUT},
        }
        if self.asset_role not in allowed[self.asset_type]:
            raise ValueError("asset_role does not match asset_type")
        if self.temporary and self.project_id is None:
            raise ValueError("temporary assets require project_id")
        if self.temporary and self.asset_role != AssetRole.MATERIAL:
            raise ValueError("only material assets may be temporary")
        return self


class AssetCreateResponse(BaseModel):
    """创建资源响应（包含预签名上传 URL）"""
    asset_id: int
    upload_url: str
    expires_in: int = 3600


class AssetImportRequest(BaseModel):
    """从 URL 导入资源"""
    url: HttpUrl
    asset_type: AssetType
    filename: str = Field(min_length=1, max_length=255)


class AssetResponse(BaseModel):
    """资源响应"""
    id: int
    owner_user_id: int
    project_id: int | None = None
    is_temporary: bool = False
    asset_type: AssetType
    asset_role: AssetRole
    library_sequence: int | None = None
    filename: str
    s3_key: str
    mime_type: str
    size_bytes: int
    is_deleted: bool
    status: AssetPreparationStatus
    validation_result: dict | None = None
    voice_reference_text: str | None = None
    thumbnail_url: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

    @classmethod
    def from_asset(cls, asset, storage_service=None):
        """Create response with optional thumbnail_url from preview_object_key."""
        from app.assets.preparation_service import sanitize_validation_result

        data = {
            "id": asset.id,
            "owner_user_id": asset.owner_user_id,
            "project_id": asset.project_id,
            "is_temporary": asset.is_temporary,
            "asset_type": asset.asset_type,
            "asset_role": asset.asset_role,
            "library_sequence": asset.library_sequence,
            "filename": asset.filename,
            "s3_key": asset.s3_key,
            "mime_type": asset.mime_type,
            "size_bytes": asset.size_bytes,
            "is_deleted": asset.is_deleted,
            "status": asset.status,
            "validation_result": (
                sanitize_validation_result(asset.validation_result)
                if asset.validation_result is not None
                else None
            ),
            "voice_reference_text": asset.voice_reference_text,
            "created_at": asset.created_at,
            "updated_at": asset.updated_at,
            "thumbnail_url": None,
        }
        thumbnail_key = asset.preview_object_key
        if thumbnail_key is None and asset.asset_type == AssetType.IMAGE:
            thumbnail_key = asset.s3_key
        if thumbnail_key and storage_service:
            data["thumbnail_url"] = storage_service.generate_presigned_download_url(
                thumbnail_key
            )
        return cls(**data)


class AssetDownloadResponse(BaseModel):
    """资源下载响应（预签名下载 URL）"""
    download_url: str
    expires_in: int = 3600


class AssetPrepareRequest(BaseModel):
    """资源准备请求"""
    voice_reference_text: str | None = None


class AssetPrepareResponse(BaseModel):
    """资源准备响应"""
    asset_id: int
    status: AssetPreparationStatus
    task_id: int | None = None
