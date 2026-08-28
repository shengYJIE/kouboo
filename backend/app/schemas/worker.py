"""Worker 相关的 Pydantic schemas"""
from pydantic import BaseModel, Field
from datetime import datetime
from typing import Any


class WorkerRegisterRequest(BaseModel):
    """Worker 注册请求"""
    worker_id: str = Field(min_length=1, max_length=255)
    capabilities: list[str]
    model_versions: dict[str, str]
    available_vram_mib: int = Field(ge=0)
    max_concurrency: int = Field(ge=1)


class WorkerRegisterResponse(BaseModel):
    """Worker 注册响应"""
    worker_id: str
    capabilities: list[str]
    model_versions: dict[str, str]
    available_vram_mib: int
    max_concurrency: int
    active_tasks: int
    enabled: bool
    last_seen_at: datetime

    model_config = {"from_attributes": True}
