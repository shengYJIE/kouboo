"""Script 相关的 Pydantic schemas"""
from pydantic import BaseModel, Field
from datetime import datetime


class ScriptCreateRequest(BaseModel):
    """创建脚本请求"""
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=50000)
    voice_id: str | None = Field(default=None, max_length=100)
    avatar_asset_id: int | None = None


class ScriptUpdateRequest(BaseModel):
    """更新脚本请求"""
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None, min_length=1, max_length=50000)
    voice_id: str | None = Field(default=None, max_length=100)
    avatar_asset_id: int | None = None


class ScriptResponse(BaseModel):
    """脚本响应"""
    id: int
    owner_user_id: int
    title: str
    content: str
    voice_id: str | None
    avatar_asset_id: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ScriptGenerateVideoRequest(BaseModel):
    """生成视频请求"""
    script_id: int
    voice_id: str | None = Field(default=None, max_length=100)
    avatar_asset_id: int | None = None
