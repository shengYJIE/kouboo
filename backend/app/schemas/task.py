"""Task 相关的 Pydantic schemas"""
from pydantic import BaseModel, Field, model_validator
from datetime import datetime
from typing import Any, Literal

from app.models.task import TaskStatus, TaskType
from app.services.task_payloads import ALLOWED_CAPABILITIES, reject_remote_urls


GenerationStage = Literal[
    "queued",
    "resources",
    "speech",
    "lipsync",
    "render",
    "finalize",
    "retrying",
    "completed",
    "failed",
    "cancelled",
]


class TaskCreateRequest(BaseModel):
    """创建任务请求"""
    task_type: TaskType
    input_data: dict[str, Any]
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=255)
    required_capability: str | None = Field(default=None, min_length=1, max_length=100)
    required_vram_mib: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_public_payload(self):
        if (
            self.required_capability is not None
            and self.required_capability not in ALLOWED_CAPABILITIES
        ):
            raise ValueError("unsupported capability")
        reject_remote_urls(self.input_data)
        return self


class TaskResponse(BaseModel):
    """任务响应"""
    id: int
    owner_user_id: int
    task_type: TaskType
    status: TaskStatus
    progress: int
    input_data: str
    output_data: str | None
    error_message: str | None
    retry_count: int
    queue_position: int | None = None
    ahead_count: int | None = None
    estimated_wait_seconds: int | None = None
    stage: GenerationStage | None = None
    stage_progress: int = Field(default=0, ge=0, le=100)
    max_retries: int = 1
    queued_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TaskClaimRequest(BaseModel):
    """Worker 认领任务请求"""
    worker_id: str = Field(min_length=1, max_length=255)
    lease_duration_seconds: int = Field(default=300, ge=60, le=3600)  # 1-60 分钟
    capabilities: list[str] | None = Field(default=None, min_length=1)


class TaskClaimResponse(BaseModel):
    """Worker 认领任务响应"""
    task_id: int
    task_type: TaskType
    input_data: dict[str, Any]
    lease_token: str
    lease_expires_at: datetime
    required_capability: str | None = None


class TaskHeartbeatRequest(BaseModel):
    """Worker 心跳续租请求"""
    worker_id: str = Field(min_length=1, max_length=255)
    lease_token: str = Field(min_length=1)
    progress: int | None = Field(default=None, ge=0, le=100)
    stage: GenerationStage | None = None
    stage_progress: int | None = Field(default=None, ge=0, le=100)
    available_vram_mib: int | None = Field(default=None, ge=0)
    lease_duration_seconds: int = Field(default=300, ge=60, le=3600)


class TaskCompleteRequest(BaseModel):
    """Worker 完成任务请求"""
    worker_id: str = Field(min_length=1, max_length=255)
    lease_token: str = Field(min_length=1)
    output_data: dict[str, Any]


class TaskFailRequest(BaseModel):
    """Worker 标记任务失败请求"""
    worker_id: str = Field(min_length=1, max_length=255)
    lease_token: str = Field(min_length=1)
    error_message: str = Field(min_length=1, max_length=2000)
    error_code: str = Field(default="GENERATION_FAILED", min_length=1, max_length=64)
    retryable: bool = False
