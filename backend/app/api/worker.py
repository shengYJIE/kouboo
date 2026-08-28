"""Worker API - GPU Worker 协议"""
import asyncio
import logging
from fastapi import APIRouter, Depends, HTTPException, status, Header
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from datetime import datetime, timedelta, timezone
import json
import hmac
from typing import Any

from app.api.deps import get_db
from app.models.task import Task, TaskStatus
from app.models.asset import Asset, AssetRole, AssetType
from app.models.project import Project
from app.schemas.asset import AssetDownloadResponse
from app.models.worker import Worker
from app.schemas.task import (
    TaskClaimRequest,
    TaskClaimResponse,
    TaskHeartbeatRequest,
    TaskCompleteRequest,
    TaskFailRequest
)
from app.schemas.worker import WorkerRegisterRequest, WorkerRegisterResponse
from app.services.task_dispatcher import find_and_claim_task, settle_generation_attempt
from app.services.storage import get_storage_service
from app.services.task_payloads import collect_asset_ids
from app.services.temporary_asset_cleanup import cleanup_settled_task_assets
from app.config import get_settings

router = APIRouter(prefix="/worker", tags=["worker"])
logger = logging.getLogger(__name__)

# Constant for cancellation 409 responses
CANCELLED_DETAIL = {
    "code": "TASK_CANCELLED",
    "message": "任务已被取消，Worker 应停止执行"
}

GENERATION_STAGE_RANGES = {
    "resources": (5, 10),
    "speech": (10, 30),
    "lipsync": (30, 80),
    "render": (80, 95),
    "finalize": (95, 99),
}


def _heartbeat_progress(request: TaskHeartbeatRequest) -> int | None:
    if request.stage is None:
        return request.progress
    if request.stage == "queued":
        return 0
    bounds = GENERATION_STAGE_RANGES.get(request.stage)
    if bounds is None:
        return None
    start, end = bounds
    stage_progress = request.stage_progress or 0
    return start + round((end - start) * stage_progress / 100)


class RemoteSourceResponse(BaseModel):
    video_id: str
    video_url: str


def _validated_remote_source_metadata(
    task: Task,
    input_data: dict[str, Any],
    output_data: dict[str, Any],
) -> tuple[int, str, str, str, int]:
    project_id = input_data.get("project_id")
    if (
        task.required_capability != "asr"
        or not isinstance(input_data.get("remote_douyin"), dict)
        or type(project_id) is not int
    ):
        raise HTTPException(status_code=400, detail="invalid remote ASR task")
    prefix = (
        f"outputs/imports/users/{task.owner_user_id}/projects/{project_id}/"
        f"tasks/{task.id}/"
    )
    video_key = output_data.get("source_video_s3_key")
    preview_key = output_data.get("preview_object_key")
    mime_type = output_data.get("source_video_mime_type")
    size_bytes = output_data.get("source_video_size_bytes")
    filename = output_data.get("source_video_filename")
    if video_key != prefix + "source.mp4":
        raise HTTPException(status_code=400, detail="invalid remote source video key")
    if preview_key != prefix + "preview.jpg":
        raise HTTPException(status_code=400, detail="invalid remote preview key")
    if mime_type != "video/mp4":
        raise HTTPException(status_code=400, detail="invalid remote source MIME type")
    if type(size_bytes) is not int or not 0 < size_bytes <= 1024 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="invalid remote source size")
    if (
        not isinstance(filename, str)
        or not filename
        or len(filename) > 255
        or ".." in filename
        or "/" in filename
        or "\\" in filename
    ):
        raise HTTPException(status_code=400, detail="invalid remote source filename")
    return project_id, video_key, preview_key, filename, size_bytes


async def _cleanup_failed_remote_source(
    object_keys: tuple[str, str] | None,
) -> None:
    if object_keys is None:
        return
    storage = get_storage_service()
    for key in object_keys:
        try:
            await asyncio.to_thread(storage.delete_object, key)
        except Exception:
            pass


def verify_worker_token(x_worker_token: str = Header(...)):
    """验证 Worker 令牌"""
    settings = get_settings()
    # 使用独立的 gpu_worker_token，并使用时间安全比较
    if not hmac.compare_digest(x_worker_token, settings.gpu_worker_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的 Worker 令牌"
        )


async def _release_worker_slot(db: AsyncSession, worker_id: str):
    """原子递减 Worker 的 active_tasks 计数"""
    worker_stmt = (
        update(Worker)
        .where(
            Worker.worker_id == worker_id,
            Worker.active_tasks > 0
        )
        .values(active_tasks=Worker.active_tasks - 1)
    )
    await db.execute(worker_stmt)


async def _settle_generation_output(
    db: AsyncSession,
    task: Task,
    output_data: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    """Create the durable output asset for a project generation task."""
    if task.required_capability != "video_generation":
        return output_data

    input_data = json.loads(task.input_data)
    project_id = input_data.get("project_id")
    if type(project_id) is not int:
        return output_data

    s3_key = output_data.get("final_video_s3_key")
    size_bytes = output_data.get("final_video_size_bytes")
    preview_object_key = output_data.get("preview_object_key")
    expected_prefix = f"outputs/task_{task.id}/"
    expected_preview_key = f"outputs/task_{task.id}/preview.jpg"
    if (
        not isinstance(s3_key, str)
        or not s3_key.startswith(expected_prefix)
        or ".." in s3_key
        or type(size_bytes) is not int
        or not 0 < size_bytes <= 1024 * 1024 * 1024
        or preview_object_key != expected_preview_key
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="生成结果缺少有效的成品对象信息",
        )

    project = await db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.owner_user_id == task.owner_user_id,
        )
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="生成项目不存在",
        )

    asset = Asset(
        owner_user_id=task.owner_user_id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.OUTPUT,
        filename=f"kouboo-task-{task.id}.mp4",
        s3_key=s3_key,
        mime_type="video/mp4",
        size_bytes=size_bytes,
        preview_object_key=preview_object_key,
    )
    db.add(asset)
    await db.flush()
    project.output_asset_id = asset.id
    project.output_expires_at = now + timedelta(days=7)
    return {**output_data, "output_asset_id": asset.id}


async def _settle_remote_asr_output(
    db: AsyncSession,
    task: Task,
    output_data: dict[str, Any],
) -> dict[str, Any]:
    """Persist transcript text for an asset-free remote ASR task."""
    if task.required_capability != "asr":
        return output_data
    input_data = json.loads(task.input_data)
    if not isinstance(input_data.get("remote_douyin"), dict):
        return output_data
    text = output_data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Remote ASR result is invalid",
        )
    project_id, video_key, preview_key, filename, size_bytes = (
        _validated_remote_source_metadata(task, input_data, output_data)
    )
    project = await db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.owner_user_id == task.owner_user_id,
        )
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project does not exist",
        )
    asset = Asset(
        owner_user_id=task.owner_user_id,
        project_id=project.id,
        is_temporary=True,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.SOURCE,
        filename=filename,
        s3_key=video_key,
        mime_type="video/mp4",
        size_bytes=size_bytes,
        preview_object_key=preview_key,
    )
    db.add(asset)
    await db.flush()
    config = json.loads(project.config_json)
    if not isinstance(config, dict):
        config = {}
    config["script"] = text
    config["source_video_asset_id"] = asset.id
    project.config_json = json.dumps(
        config,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    project.config_version += 1
    return {**output_data, "source_video_asset_id": asset.id}


async def _settle_asset_preparation_output(
    db: AsyncSession,
    task: Task,
    output_data: dict[str, Any],
) -> dict[str, Any]:
    """Safely settle only the Asset currently linked to this preparation task."""
    input_data = json.loads(task.input_data)
    operation = input_data.get("operation")
    if operation not in ("avatar_prepare", "voice_prepare", "material_preview"):
        return output_data
    asset_id = input_data.get("asset_id")
    if type(asset_id) is not int:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid asset_id in task payload",
        )
    valid = output_data.get("valid")
    validation_result = output_data.get("validation_result")
    preview_object_key = output_data.get("preview_object_key")
    if operation == "material_preview":
        from app.assets.preparation_service import current_preparation_asset
        current = await current_preparation_asset(db, task)
        if current is None:
            return {}
        asset, _ = current
        expected_key = f"users/{task.owner_user_id}/assets/previews/{asset.id}.jpg"
        if preview_object_key != expected_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="preview_object_key does not match asset",
            )
        from app.models.asset import AssetPreparationStatus
        asset.status = AssetPreparationStatus.READY
        asset.validation_result = None
        asset.preview_object_key = preview_object_key
        return {}
    if type(valid) is not bool or not isinstance(validation_result, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid preparation result structure",
        )

    from app.assets.preparation_service import (
        current_preparation_asset,
        sanitize_validation_result,
    )
    safe_validation = sanitize_validation_result(validation_result)
    safe_output: dict[str, Any] = {
        "valid": valid,
        "validation_result": safe_validation,
    }
    voice_reference_text: str | None = None
    if operation == "voice_prepare" and valid:
        raw_reference_text = output_data.get("voice_reference_text")
        if not isinstance(raw_reference_text, str) or not raw_reference_text.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="voice_prepare with valid=true requires voice_reference_text",
            )
        voice_reference_text = raw_reference_text.strip()
        safe_output["voice_reference_text"] = voice_reference_text
    current = await current_preparation_asset(db, task)
    if current is None:
        return safe_output
    asset, operation = current

    if preview_object_key is not None:
        if not isinstance(preview_object_key, str):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="preview_object_key must be a string",
            )
        expected_key = f"users/{task.owner_user_id}/assets/previews/{asset.id}.jpg"
        if preview_object_key != expected_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="preview_object_key does not match asset",
            )

    from app.models.asset import AssetPreparationStatus
    if valid:
        if operation == "avatar_prepare" and not preview_object_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="avatar_prepare with valid=true requires preview_object_key",
            )
        asset.status = AssetPreparationStatus.READY
        asset.validation_result = safe_validation
        if operation == "voice_prepare":
            asset.voice_reference_text = voice_reference_text
        if preview_object_key:
            asset.preview_object_key = preview_object_key
    else:
        asset.status = AssetPreparationStatus.FAILED
        if "error_message" not in safe_validation:
            safe_validation["error_code"] = "ASSET_VALIDATION_FAILED"
            safe_validation["error_message"] = (
                "数字人资源质检未通过"
                if operation == "avatar_prepare"
                else "声音资源质检未通过"
            )
        asset.validation_result = safe_validation
        asset.preview_object_key = None
    return safe_output


async def _settle_cancellation(
    db: AsyncSession,
    task_id: int,
    worker_id: str,
    lease_token: str
) -> bool:
    """
    尝试协作式取消结算：将 PROCESSING + cancel_requested 任务终态化为 CANCELLED。

    返回 True 如果成功结算取消；False 如果条件不满足（任务已被其他操作处理）。
    """
    now = datetime.now(timezone.utc)

    # 原子条件更新：PROCESSING + cancel_requested + matching worker/lease -> CANCELLED
    cancel_stmt = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == worker_id,
            Task.lease_token == lease_token,
            Task.cancel_requested.is_(True)
        )
        .values(
            status=TaskStatus.CANCELLED,
            stage="cancelled",
            stage_progress=100,
            completed_at=now,
            lease_token=None,
            lease_expires_at=None
        )
    )

    result = await db.execute(cancel_stmt)

    if result.rowcount == 1:
        # 成功结算取消，原子递减 Worker 计数
        task = await db.get(Task, task_id)
        if task is not None:
            from app.assets.preparation_service import fail_current_preparation_asset
            await fail_current_preparation_asset(
                db,
                task,
                error_code="PREPARATION_CANCELLED",
                error_message="资源准备已取消，可重新检测",
            )
        await _release_worker_slot(db, worker_id)
        await db.commit()
        if task is not None:
            await cleanup_settled_task_assets(db, task)
        return True

    return False


@router.get(
    "/tasks/{task_id}/assets/{asset_id}/download",
    response_model=AssetDownloadResponse,
)
async def worker_asset_download(
    task_id: int,
    asset_id: int,
    x_worker_id: str = Header(...),
    x_lease_token: str = Header(...),
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_worker_token),
):
    """Issue a download URL only to the Worker holding this task's lease."""
    result = await db.execute(
        select(Task).where(
            Task.id == task_id,
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == x_worker_id,
            Task.lease_token == x_lease_token,
        )
    )
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Worker lease does not match",
        )

    if asset_id not in collect_asset_ids(json.loads(task.input_data)):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="资源不存在",
        )

    asset_result = await db.execute(
        select(Asset).where(
            Asset.id == asset_id,
            Asset.owner_user_id == task.owner_user_id,
            Asset.is_deleted.is_(False),
        )
    )
    asset = asset_result.scalar_one_or_none()
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="资源不存在",
        )

    download_url = get_storage_service().generate_presigned_download_url(asset.s3_key)
    return AssetDownloadResponse(download_url=download_url)


@router.get(
    "/tasks/{task_id}/remote-source",
    response_model=RemoteSourceResponse,
)
async def worker_remote_source(
    task_id: int,
    x_worker_id: str = Header(...),
    x_lease_token: str = Header(...),
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_worker_token),
):
    """Resolve a fresh Douyin CDN URL for the Worker holding this lease."""
    task = await db.scalar(
        select(Task).where(
            Task.id == task_id,
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == x_worker_id,
            Task.lease_token == x_lease_token,
        )
    )
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Worker lease does not match",
        )

    payload = json.loads(task.input_data)
    remote = payload.get("remote_douyin")
    if task.required_capability != "asr" or not isinstance(remote, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Task has no remote Douyin source",
        )
    expected_video_id = remote.get("video_id")
    video_url = remote.get("video_url")
    if not isinstance(video_url, str) or not isinstance(expected_video_id, str):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid remote Douyin source",
        )
    return RemoteSourceResponse(
        video_id=expected_video_id,
        video_url=video_url,
    )


@router.post("/register", response_model=WorkerRegisterResponse)
async def register_worker(
    request: WorkerRegisterRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_worker_token)
):
    """Worker 注册/更新元数据（幂等）"""
    now = datetime.now(timezone.utc)

    # 使用数据库原生 upsert 实现原子注册
    # PostgreSQL: INSERT ... ON CONFLICT DO UPDATE
    # SQLite: INSERT ... ON CONFLICT DO UPDATE (3.24.0+)
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    # 检测数据库方言
    dialect_name = db.get_bind().dialect.name

    # 完整的插入数据（包括首次创建时的默认值）
    worker_data = {
        "worker_id": request.worker_id,
        "capabilities_json": json.dumps(request.capabilities),
        "model_versions_json": json.dumps(request.model_versions),
        "available_vram_mib": request.available_vram_mib,
        "max_concurrency": request.max_concurrency,
        "active_tasks": 0,  # 首次创建时的默认值
        "enabled": True,    # 首次创建时的默认值
        "last_seen_at": now,
        "created_at": now,
        "updated_at": now,
    }

    stmt: Any
    if dialect_name == "postgresql":
        stmt = pg_insert(Worker).values(**worker_data)
        stmt = stmt.on_conflict_do_update(
            index_elements=["worker_id"],
            set_={
                "capabilities_json": stmt.excluded.capabilities_json,
                "model_versions_json": stmt.excluded.model_versions_json,
                "available_vram_mib": stmt.excluded.available_vram_mib,
                "max_concurrency": stmt.excluded.max_concurrency,
                "last_seen_at": stmt.excluded.last_seen_at,
                "updated_at": stmt.excluded.updated_at,
                # 不更新 active_tasks 和 enabled，保留现有值
            }
        )
    elif dialect_name == "sqlite":
        stmt = sqlite_insert(Worker).values(**worker_data)
        stmt = stmt.on_conflict_do_update(
            index_elements=["worker_id"],
            set_={
                "capabilities_json": stmt.excluded.capabilities_json,
                "model_versions_json": stmt.excluded.model_versions_json,
                "available_vram_mib": stmt.excluded.available_vram_mib,
                "max_concurrency": stmt.excluded.max_concurrency,
                "last_seen_at": stmt.excluded.last_seen_at,
                "updated_at": stmt.excluded.updated_at,
                # 不更新 active_tasks 和 enabled，保留现有值
            }
        )
    else:
        raise RuntimeError(f"Unsupported database dialect: {dialect_name}")

    await db.execute(stmt)
    await db.commit()

    # 读取最终状态（保留 active_tasks 和 enabled）
    result = await db.execute(
        select(Worker).where(Worker.worker_id == request.worker_id)
    )
    worker = result.scalar_one()

    return WorkerRegisterResponse(
        worker_id=worker.worker_id,
        capabilities=json.loads(worker.capabilities_json),
        model_versions=json.loads(worker.model_versions_json),
        available_vram_mib=worker.available_vram_mib,
        max_concurrency=worker.max_concurrency,
        active_tasks=worker.active_tasks,
        enabled=worker.enabled,
        last_seen_at=worker.last_seen_at
    )


@router.post("/claim", response_model=TaskClaimResponse)
async def claim_task(
    request: TaskClaimRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_worker_token)
):
    """Worker 认领任务（包括租约过期的任务）"""
    result = await find_and_claim_task(
        db,
        request.worker_id,
        request.lease_duration_seconds,
        claim_capabilities=request.capabilities
    )

    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="没有可用任务"
        )

    task, lease_token = result
    if task.lease_expires_at is None:
        raise RuntimeError("claimed task is missing lease expiry")

    input_data = json.loads(task.input_data)
    if isinstance(input_data.get("timings"), dict) and task.created_at is not None:
        created_at = task.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        input_data["timings"]["queue_wait_ms"] = max(
            0, round((datetime.now(timezone.utc) - created_at).total_seconds() * 1000)
        )
    return TaskClaimResponse(
        task_id=task.id,
        task_type=task.task_type,
        input_data=input_data,
        lease_token=lease_token,
        lease_expires_at=task.lease_expires_at,
        required_capability=task.required_capability
    )


@router.post("/tasks/{task_id}/heartbeat", status_code=status.HTTP_204_NO_CONTENT)
async def heartbeat(
    task_id: int,
    request: TaskHeartbeatRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_worker_token)
):
    """Worker 心跳续租"""
    now = datetime.now(timezone.utc)
    mapped_progress = _heartbeat_progress(request)
    values: dict[str, Any] = {
        "lease_expires_at": now + timedelta(seconds=request.lease_duration_seconds),
    }
    if mapped_progress is not None:
        values["progress"] = mapped_progress
    if request.stage in GENERATION_STAGE_RANGES or request.stage == "queued":
        values["stage"] = request.stage
        values["stage_progress"] = request.stage_progress or 0

    # 使用条件更新尝试正常心跳续租（不包括 cancel_requested 的任务）
    heartbeat_stmt = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == request.worker_id,
            Task.lease_token == request.lease_token,
            Task.cancel_requested.is_(False)
        )
        .values(**values)
    )

    result = await db.execute(heartbeat_stmt)

    if result.rowcount == 1:
        # 正常续租成功
        await db.execute(
            update(Worker)
            .where(Worker.worker_id == request.worker_id)
            .values(last_seen_at=now)
        )
        await db.commit()
        logger.info(
            json.dumps(
                {
                    "event": "worker_heartbeat",
                    "task_id": task_id,
                    "worker_id": request.worker_id,
                    "stage": request.stage,
                    "stage_progress": request.stage_progress,
                    "free_vram_mib": request.available_vram_mib,
                }
            )
        )
        return

    # 条件更新失败，尝试取消结算
    await db.rollback()

    if await _settle_cancellation(db, task_id, request.worker_id, request.lease_token):
        # 成功结算取消
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=CANCELLED_DETAIL
        )

    # 取消结算也失败，回退到原有错误处理逻辑
    await db.rollback()
    task_result = await db.execute(
        select(Task).where(Task.id == task_id).execution_options(populate_existing=True)
    )
    task = task_result.scalar_one_or_none()

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在"
        )

    if task.status != TaskStatus.PROCESSING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="任务状态不是 processing"
        )

    if task.worker_id != request.worker_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Worker ID 不匹配"
        )

    if task.lease_token != request.lease_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="租约令牌不匹配"
        )


@router.post("/tasks/{task_id}/complete", status_code=status.HTTP_204_NO_CONTENT)
async def complete_task(
    task_id: int,
    request: TaskCompleteRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_worker_token)
):
    """Worker 完成任务"""
    now = datetime.now(timezone.utc)

    # 使用条件更新尝试正常完成（不包括 cancel_requested 的任务）
    complete_stmt = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == request.worker_id,
            Task.lease_token == request.lease_token,
            Task.cancel_requested.is_(False)
        )
        .values(
            status=TaskStatus.COMPLETED,
            progress=100,
            stage="completed",
            stage_progress=100,
            error_message=None,
            output_data=json.dumps(request.output_data),
            completed_at=now,
            lease_token=None,
            lease_expires_at=None
        )
    )

    result = await db.execute(complete_stmt)

    if result.rowcount == 1:
        task = await db.get(Task, task_id)
        if task is None:
            await db.rollback()
            raise HTTPException(status_code=404, detail="任务不存在")
        input_data = json.loads(task.input_data)
        cleanup_keys: tuple[str, str] | None = None
        try:
            remote_metadata = _validated_remote_source_metadata(
                task, input_data, request.output_data
            )
            cleanup_keys = (remote_metadata[1], remote_metadata[2])
        except HTTPException:
            pass
        try:
            output_data = await _settle_generation_output(
                db,
                task,
                request.output_data,
                now,
            )
            output_data = await _settle_remote_asr_output(db, task, output_data)
            output_data = await _settle_asset_preparation_output(db, task, output_data)
            task.output_data = json.dumps(output_data)
            # 正常完成成功，原子递减 Worker 计数
            await _release_worker_slot(db, request.worker_id)
            await db.commit()
        except Exception:
            await db.rollback()
            await _cleanup_failed_remote_source(cleanup_keys)
            raise
        await cleanup_settled_task_assets(db, task)
        return

    # 条件更新失败，尝试取消结算
    await db.rollback()

    if await _settle_cancellation(db, task_id, request.worker_id, request.lease_token):
        # 成功结算取消
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=CANCELLED_DETAIL
        )

    # 取消结算也失败，回退到原有错误处理逻辑
    await db.rollback()
    task_result = await db.execute(
        select(Task).where(Task.id == task_id).execution_options(populate_existing=True)
    )
    task = task_result.scalar_one_or_none()

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在"
        )

    if task.status != TaskStatus.PROCESSING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="任务状态不是 processing"
        )

    if task.worker_id != request.worker_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Worker ID 不匹配"
        )

    if task.lease_token != request.lease_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="租约令牌不匹配"
        )


@router.post("/tasks/{task_id}/fail", status_code=status.HTTP_204_NO_CONTENT)
async def fail_task(
    task_id: int,
    request: TaskFailRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_worker_token)
):
    """Worker 标记任务失败"""
    now = datetime.now(timezone.utc)

    settled_generation = await settle_generation_attempt(
        db,
        task_id=task_id,
        worker_id=request.worker_id,
        lease_token=request.lease_token,
        error_message=request.error_message,
        retryable=request.retryable,
        now=now,
    )
    if settled_generation is not None:
        terminal = settled_generation.status == TaskStatus.FAILED
        await db.commit()
        if terminal:
            await cleanup_settled_task_assets(db, settled_generation)
        return
    await db.rollback()

    # 使用条件更新尝试正常失败（不包括 cancel_requested 的任务）
    fail_stmt = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == request.worker_id,
            Task.lease_token == request.lease_token,
            Task.cancel_requested.is_(False)
        )
        .values(
            status=TaskStatus.FAILED,
            error_message=request.error_message,
            completed_at=now,
            lease_token=None,
            lease_expires_at=None,
            retry_count=Task.retry_count + 1
        )
    )

    result = await db.execute(fail_stmt)

    if result.rowcount == 1:
        # Settle preparation assets on failure
        task = await db.get(Task, task_id)
        if task is not None:
            input_data = json.loads(task.input_data)
            operation = input_data.get("operation")
            if operation in ("avatar_prepare", "voice_prepare", "material_preview"):
                from app.assets.preparation_service import fail_current_preparation_asset
                generic_message = {
                    "avatar_prepare": "数字人资源质检未通过",
                    "voice_prepare": "声音资源质检未通过",
                    "material_preview": "素材预览生成失败",
                }[operation]
                task.error_message = generic_message
                await fail_current_preparation_asset(
                    db,
                    task,
                    error_code="PREPARATION_FAILED",
                    error_message=generic_message,
                )

        # 正常失败成功，原子递减 Worker 计数
        await _release_worker_slot(db, request.worker_id)
        await db.commit()
        if task is not None:
            await cleanup_settled_task_assets(db, task)
        return

    # 条件更新失败，尝试取消结算
    await db.rollback()

    if await _settle_cancellation(db, task_id, request.worker_id, request.lease_token):
        # 成功结算取消
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=CANCELLED_DETAIL
        )

    # 取消结算也失败，回退到原有错误处理逻辑
    await db.rollback()
    task_result = await db.execute(
        select(Task).where(Task.id == task_id).execution_options(populate_existing=True)
    )
    task = task_result.scalar_one_or_none()

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在"
        )

    if task.status != TaskStatus.PROCESSING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="任务状态不是 processing"
        )

    if task.worker_id != request.worker_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Worker ID 不匹配"
        )

    if task.lease_token != request.lease_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="租约令牌不匹配"
        )
