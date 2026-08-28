"""项目相关的 Pydantic schemas"""
import json
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from datetime import datetime
from app.models.task import TaskStatus


class ProjectCreateRequest(BaseModel):
    """创建项目请求"""
    title: str = Field(min_length=1, max_length=255)
    config_json: str = Field(default="{}")
    script: str | None = None
    voice_asset_id: int | None = Field(default=None, gt=0)
    avatar_asset_id: int | None = Field(default=None, gt=0)

    @field_validator("config_json")
    @classmethod
    def validate_config_json(cls, value: str) -> str:
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("config_json must be valid JSON") from exc
        if not isinstance(parsed, dict):
            raise ValueError("config_json must be a JSON object")
        return value

    def config(self) -> dict:
        value = json.loads(self.config_json)
        if self.script is not None:
            value["script"] = self.script
        if self.voice_asset_id is not None:
            value["voice_asset_id"] = self.voice_asset_id
        if self.avatar_asset_id is not None:
            value["avatar_asset_id"] = self.avatar_asset_id
        return value


class ProjectUpdateRequest(BaseModel):
    """Versioned project metadata/config update."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    config_json: str | None = None
    config_version: int = Field(ge=1)

    @field_validator("config_json")
    @classmethod
    def validate_config_json(cls, value: str | None) -> str | None:
        if value is None:
            return value
        parsed = json.loads(value)
        if not isinstance(parsed, dict):
            raise ValueError("config_json must be a JSON object")
        return value


class ProjectResponse(BaseModel):
    """项目响应"""
    id: int
    owner_user_id: int
    title: str
    config_json: str
    config_version: int
    output_asset_id: int | None
    output_expires_at: datetime | None
    task_status: TaskStatus | None = None
    task_progress: int | None = None
    cover_url: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProjectGenerateRequest(BaseModel):
    """Owned inputs required for one complete generation task."""

    source_audio_asset_id: int | None = Field(default=None, gt=0)
    voice_asset_id: int = Field(gt=0)
    voice_reference_text: str | None = Field(default=None, min_length=1, max_length=2000)
    avatar_asset_id: int = Field(gt=0)
    style_prompt: str | None = Field(default=None, min_length=1, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=255)


class ProjectGenerateResponse(BaseModel):
    task_id: int
    project_id: int
    status: TaskStatus
    required_capability: str


class ProjectRewriteRequest(BaseModel):
    """One whole-script rewrite request from the mobile editor."""

    text: str = Field(min_length=1, max_length=20_000)
    style_prompt: str | None = Field(default=None, min_length=1, max_length=500)


class ProjectCopywritingRequest(BaseModel):
    """Brief used to generate a new marketing script."""

    template: Literal[
        "xiaohongshu_seeding",
        "douyin_short_video",
        "moments_marketing",
        "professional_review",
        "storytelling",
    ]
    max_length: int = Field(default=200, ge=50, le=2000)
    product_name: str = Field(min_length=1, max_length=120)
    selling_points: str | None = Field(default=None, max_length=2000)
    target_audience: str | None = Field(default=None, max_length=500)
    promotion: str | None = Field(default=None, max_length=500)
    persona_style: str | None = Field(default=None, max_length=500)


class SentenceCreateRequest(BaseModel):
    """创建句子请求"""
    text: str = Field(min_length=1)
    emotion: str = Field(default="neutral", max_length=32)
    position: int = Field(ge=0)


class SentenceUpdateRequest(BaseModel):
    """更新句子请求"""
    text: str = Field(min_length=1)
    emotion: str | None = Field(default=None, max_length=32)


class SentenceResponse(BaseModel):
    """句子响应"""
    id: int
    project_id: int
    position: int
    text: str
    emotion: str
    text_version: int
    audio_version: int
    lipsync_version: int
    render_version: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
