"""Task API - 任务管理（用户端）"""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
import json
from datetime import datetime, timezone
from typing import cast

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.models.asset import Asset
from app.models.task import Task, TaskStatus
from app.schemas.task import TaskCreateRequest, TaskResponse
from app.services.task_payloads import collect_asset_ids
from app.services.temporary_asset_cleanup import cleanup_settled_task_assets
from app.services.generation_queue import (
    FINAL_CAPABILITY,
    QueueLimitError,
    QueueSnapshot,
    enqueue_generation,
    queue_snapshot,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _user_task_response(
    task: Task,
    snapshot: QueueSnapshot | None = None,
) -> TaskResponse:
    """Hide Worker-only remote media handoff values from user responses."""
    data = json.loads(task.input_data)
    remote = data.get("remote_douyin")
    if isinstance(remote, dict):
        remote.pop("video_url", None)
    return TaskResponse.model_validate(
        {
            **task.__dict__,
            "input_data": json.dumps(data, ensure_ascii=False),
            "queued_at": task.original_queued_at,
            "queue_position": snapshot.queue_position if snapshot else None,
            "ahead_count": snapshot.ahead_count if snapshot else None,
            "estimated_wait_seconds": snapshot.estimated_wait_seconds if snapshot else None,
        }
    )


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
async def create_task(
    request: TaskCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """创建任务（支持幂等性）"""
    # 捕获 owner_user_id，防止 rollback 后访问 current_user 触发 MissingGreenlet
    owner_user_id = current_user.id

    asset_ids = collect_asset_ids(request.input_data)
    if asset_ids:
        result = await db.execute(
            select(Asset.id).where(
                Asset.id.in_(asset_ids),
                Asset.owner_user_id == owner_user_id,
                Asset.is_deleted.is_(False),
            )
        )
        if set(result.scalars()) != asset_ids:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="资源不存在",
            )

    if request.required_capability == FINAL_CAPABILITY:
        try:
            task = await enqueue_generation(
                db,
                owner_user_id=owner_user_id,
                payload=request.input_data,
                idempotency_key=request.idempotency_key,
            )
        except QueueLimitError as exc:
            message = {
                "USER_QUEUE_LIMIT": "当前账号已有 2 个未完成生成任务",
                "QUEUE_FULL": "生成队列已满，请稍后重试",
            }[exc.code]
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"code": exc.code, "message": message},
            )
        return _user_task_response(task, await queue_snapshot(db, task))

    # 如果提供了幂等性键，先检查是否已存在
    if request.idempotency_key:
        result = await db.execute(
            select(Task).where(
                Task.owner_user_id == owner_user_id,
                Task.idempotency_key == request.idempotency_key
            )
        )
        existing_task = cast(Task | None, result.scalar_one_or_none())
        if existing_task:
            return _user_task_response(existing_task)

    # 创建新任务
    try:
        task = Task(
            owner_user_id=owner_user_id,
            task_type=request.task_type,
            status=TaskStatus.PENDING,
            input_data=json.dumps(request.input_data),
            idempotency_key=request.idempotency_key,
            required_capability=request.required_capability,
            required_vram_mib=request.required_vram_mib
        )
        db.add(task)
        await db.commit()
        await db.refresh(task)
        return _user_task_response(task)
    except IntegrityError:
        # 仅在提供了非空幂等性键时，才将 IntegrityError 视为幂等性竞争
        await db.rollback()
        if request.idempotency_key:
            result = await db.execute(
                select(Task).where(
                    Task.owner_user_id == owner_user_id,
                    Task.idempotency_key == request.idempotency_key
                )
            )
            existing_task = cast(Task | None, result.scalar_one_or_none())
            if existing_task:
                return _user_task_response(existing_task)
        # 无幂等性键或找不到匹配任务，重新抛出原始错误
        raise
    except Exception:
        # 任何其他异常都显式回滚
        await db.rollback()
        raise


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取任务详情（用户隔离）"""
    result = await db.execute(
        select(Task).where(
            Task.id == task_id,
            Task.owner_user_id == current_user.id
        )
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在"
        )
    return _user_task_response(task, await queue_snapshot(db, task))


@router.get("", response_model=list[TaskResponse])
async def list_tasks(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    status_filter: TaskStatus | None = None,
    limit: int = 50,
    offset: int = 0
):
    """获取任务列表（用户隔离）"""
    query = select(Task).where(Task.owner_user_id == current_user.id)
    if status_filter:
        query = query.where(Task.status == status_filter)
    query = query.order_by(Task.created_at.desc()).limit(limit).offset(offset)

    result = await db.execute(query)
    tasks = result.scalars().all()
    return [_user_task_response(task) for task in tasks]


@router.post("/{task_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """取消任务（用户隔离）- 使用原子 CAS 防止 claim/cancel 竞争"""
    owner_user_id = current_user.id
    now = datetime.now(timezone.utc)

    # 尝试原子取消 PENDING 任务
    pending_cancel = update(Task).where(
        Task.id == task_id,
        Task.owner_user_id == owner_user_id,
        Task.status == TaskStatus.PENDING
    ).values(
        status=TaskStatus.CANCELLED,
        stage="cancelled",
        stage_progress=100,
        completed_at=now,
    )
    result = await db.execute(pending_cancel)

    if result.rowcount == 1:
        task = await db.get(Task, task_id)
        if task is not None:
            from app.assets.preparation_service import fail_current_preparation_asset
            await fail_current_preparation_asset(
                db,
                task,
                error_code="PREPARATION_CANCELLED",
                error_message="资源准备已取消，可重新检测",
            )
        await db.commit()
        if task is not None:
            await cleanup_settled_task_assets(db, task)
        return

    # 尝试原子设置 PROCESSING 任务的取消标志
    processing_cancel = update(Task).where(
        Task.id == task_id,
        Task.owner_user_id == owner_user_id,
        Task.status == TaskStatus.PROCESSING
    ).values(
        cancel_requested=True
    )
    result = await db.execute(processing_cancel)

    if result.rowcount == 1:
        await db.commit()
        return

    # 两次 CAS 都失败，查询区分 404 和终态 400
    task_result = await db.execute(
        select(Task).where(
            Task.id == task_id,
            Task.owner_user_id == owner_user_id
        )
    )
    task = task_result.scalar_one_or_none()

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="任务不存在"
        )

    # 任务存在但状态不可取消
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"无法取消 {task.status} 状态的任务"
    )
