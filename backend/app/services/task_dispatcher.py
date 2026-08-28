"""任务调度服务 - 能力感知的任务分配"""
import secrets
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, or_, and_, update, exists, false
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from app.models.task import Task, TaskStatus, TaskType
from app.models.worker import Worker
from app.services.task_payloads import ALLOWED_CAPABILITIES
from app.services.temporary_asset_cleanup import cleanup_settled_task_assets
from app.services.generation_queue import FINAL_CAPABILITY, MAX_RETRIES


def generate_lease_token() -> str:
    """生成加密安全的租约令牌"""
    return secrets.token_urlsafe(32)


async def _settle_one_expired_cancellation(
    db: AsyncSession,
    now: datetime
) -> bool:
    """定位并结算一个过期的取消请求任务，释放旧 Worker 槽位

    返回: True 如果找到并尝试结算候选任务, False 如果没有候选任务
    """
    # 查找最旧的过期取消任务
    candidate_result = await db.execute(
        select(Task).where(
            and_(
                Task.status == TaskStatus.PROCESSING,
                Task.cancel_requested.is_(True),
                Task.lease_expires_at < now
            )
        ).order_by(Task.lease_expires_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    candidate = candidate_result.scalar_one_or_none()

    if candidate is None:
        return False

    # 记录原始状态用于 CAS
    original_worker_id = candidate.worker_id
    original_lease_token = candidate.lease_token
    original_lease_expires_at = candidate.lease_expires_at

    # CAS 更新任务：要求所有关键字段未被修改
    cas_update = (
        update(Task)
        .where(
            Task.id == candidate.id,
            Task.status == TaskStatus.PROCESSING,
            Task.cancel_requested.is_(True),
            Task.worker_id == original_worker_id,
            Task.lease_token == original_lease_token,
            Task.lease_expires_at == original_lease_expires_at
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

    cas_result = await db.execute(cas_update)

    # 如果 CAS 失败，另一个事务已经处理了这个任务
    if cas_result.rowcount != 1:
        await db.rollback()
        return True

    # CAS 成功，释放旧 Worker 的活跃槽位（如果存在）
    if original_worker_id:
        await db.execute(
            update(Worker)
            .where(
                Worker.worker_id == original_worker_id,
                Worker.active_tasks > 0
            )
            .values(active_tasks=Worker.active_tasks - 1)
        )

    from app.assets.preparation_service import fail_current_preparation_asset
    await fail_current_preparation_asset(
        db,
        candidate,
        error_code="PREPARATION_CANCELLED",
        error_message="资源准备已取消，可重新检测",
    )
    await db.commit()
    await cleanup_settled_task_assets(db, candidate)
    return True


async def settle_generation_attempt(
    db: AsyncSession,
    *,
    task_id: int,
    worker_id: str,
    lease_token: str,
    error_message: str,
    retryable: bool,
    now: datetime | None = None,
) -> Task | None:
    """Atomically settle only the current final-generation lease."""
    task = await db.scalar(
        select(Task)
        .where(
            Task.id == task_id,
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == worker_id,
            Task.lease_token == lease_token,
            Task.cancel_requested.is_(False),
            or_(
                Task.required_capability == FINAL_CAPABILITY,
                and_(
                    Task.required_capability.is_(None),
                    Task.task_type == TaskType.VIDEO_GENERATION,
                ),
            ),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        return None

    settled_at = now or datetime.now(timezone.utc)
    if retryable and task.retry_count < MAX_RETRIES:
        task.status = TaskStatus.PENDING
        task.stage = "retrying"
        task.stage_progress = 0
        task.progress = 0
        task.retry_count += 1
        task.started_at = None
        task.completed_at = None
    else:
        task.status = TaskStatus.FAILED
        task.stage = "failed"
        task.completed_at = settled_at
    task.worker_id = None
    task.lease_token = None
    task.lease_expires_at = None
    task.error_message = error_message
    await db.execute(
        update(Worker)
        .where(Worker.worker_id == worker_id, Worker.active_tasks > 0)
        .values(active_tasks=Worker.active_tasks - 1)
    )
    await db.flush()
    return task


async def _settle_one_expired_generation(db: AsyncSession, now: datetime) -> bool:
    candidate = await db.scalar(
        select(Task)
        .where(
            Task.status == TaskStatus.PROCESSING,
            Task.lease_expires_at < now,
            Task.cancel_requested.is_(False),
            or_(
                Task.required_capability == FINAL_CAPABILITY,
                and_(
                    Task.required_capability.is_(None),
                    Task.task_type == TaskType.VIDEO_GENERATION,
                ),
            ),
        )
        .order_by(Task.lease_expires_at.asc(), Task.id.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if candidate is None or candidate.worker_id is None or candidate.lease_token is None:
        return False

    settled = await settle_generation_attempt(
        db,
        task_id=candidate.id,
        worker_id=candidate.worker_id,
        lease_token=candidate.lease_token,
        error_message="Worker lease expired",
        retryable=True,
        now=now,
    )
    if settled is None:
        await db.rollback()
        return True
    terminal = settled.status == TaskStatus.FAILED
    await db.commit()
    if terminal:
        await cleanup_settled_task_assets(db, settled)
    return True


class TaskDispatcher:
    """Owner-scoped typed task dispatcher"""

    def __init__(self, db: AsyncSession, owner_user_id: int):
        self.db = db
        self.owner_user_id = owner_user_id

    async def dispatch(
        self,
        *,
        capability: str,
        payload: dict,
        project_id: int | None = None,
        asset_ids: tuple[int, ...] = (),
        idempotency_key: str | None = None,
        commit: bool = True,
    ) -> Task:
        """Dispatch a typed task with owner/ref validation"""
        import json
        from app.models.project import Project
        from app.models.asset import Asset

        # Validate capability
        if capability not in ALLOWED_CAPABILITIES:
            raise ValueError("unsupported capability")

        # Validate project ownership if provided
        if project_id is not None:
            proj_result = await self.db.execute(
                select(Project).where(
                    Project.id == project_id,
                    Project.owner_user_id == self.owner_user_id
                )
            )
            if proj_result.scalar_one_or_none() is None:
                raise ValueError("invalid reference")

        # Validate asset ownership and deletion status
        for asset_id in asset_ids:
            asset_result = await self.db.execute(
                select(Asset).where(
                    Asset.id == asset_id,
                    Asset.owner_user_id == self.owner_user_id,
                    Asset.is_deleted.is_(False)
                )
            )
            if asset_result.scalar_one_or_none() is None:
                raise ValueError("invalid reference")

        if capability == "video_generation":
            from app.services.generation_queue import enqueue_generation

            return await enqueue_generation(
                self.db,
                owner_user_id=self.owner_user_id,
                payload=payload,
                idempotency_key=idempotency_key,
                commit=commit,
            )

        # Create task
        from app.models.task import TaskType, TaskStatus
        task = Task(
            owner_user_id=self.owner_user_id,
            task_type=TaskType.VIDEO_GENERATION,
            status=TaskStatus.PENDING,
            required_capability=capability,
            input_data=json.dumps(payload),
            idempotency_key=idempotency_key,
        )
        self.db.add(task)

        if commit:
            try:
                await self.db.commit()
            except Exception:
                await self.db.rollback()
                raise
        else:
            # Flush to obtain task.id without committing
            try:
                await self.db.flush()
            except Exception:
                await self.db.rollback()
                raise

        return task


async def find_and_claim_task(
    db: AsyncSession,
    worker_id: str,
    lease_duration_seconds: int,
    claim_capabilities: list[str] | None = None
) -> tuple[Task, str] | None:
    """为 Worker 查找并认领兼容任务，先结算所有过期的取消请求

    返回: (Task, lease_token) 或 None
    """
    # 反复结算过期的取消请求任务直到没有更多候选
    while await _settle_one_expired_cancellation(db, datetime.now(timezone.utc)):
        pass
    while await _settle_one_expired_generation(db, datetime.now(timezone.utc)):
        pass

    # 重新计算 now 用于接下来的认领逻辑
    now = datetime.now(timezone.utc)

    # 1. 读取 Worker 快照（无锁）以构建候选查询
    result = await db.execute(
        select(Worker)
        .where(Worker.worker_id == worker_id)
        .execution_options(populate_existing=True)
    )
    worker_snapshot = result.scalar_one_or_none()

    if not worker_snapshot:
        return None

    # 解析能力列表
    import json
    registered_capabilities = json.loads(worker_snapshot.capabilities_json)

    # 如果提供了 claim_capabilities，验证它们都在注册能力中
    if claim_capabilities is not None:
        if not claim_capabilities:
            # 空列表无效
            return None
        # 检查所有 claim_capabilities 是否都在 registered_capabilities 中
        for cap in claim_capabilities:
            if cap not in registered_capabilities:
                # Worker 试图声明未注册的能力，拒绝
                return None
        # 使用声明的能力子集
        capabilities = claim_capabilities
    else:
        # 使用全部注册能力
        capabilities = registered_capabilities

    # 2. 查找兼容任务并锁定（SKIP LOCKED 避免争用）
    # 构建能力过滤条件
    capability_filter: ColumnElement[bool] = Task.required_capability.in_(capabilities)
    if "video_generation" in capabilities:
        capability_filter = or_(
            capability_filter,
            and_(
                Task.required_capability.is_(None),
                Task.task_type == TaskType.VIDEO_GENERATION,
            ),
        )

    # 构建 VRAM 过滤条件
    vram_filter = or_(
        Task.required_vram_mib.is_(None),
        Task.required_vram_mib <= worker_snapshot.available_vram_mib
    )

    # 查找可认领任务
    available_status = or_(
        Task.status == TaskStatus.PENDING,
        and_(
            Task.status == TaskStatus.PROCESSING,
            Task.lease_expires_at < now,
        ),
    )
    if worker_snapshot.active_tasks >= worker_snapshot.max_concurrency:
        available_status = and_(
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == worker_id,
            Task.lease_expires_at < now,
        )

    final_generation = or_(
        Task.required_capability == FINAL_CAPABILITY,
        and_(
            Task.required_capability.is_(None),
            Task.task_type == TaskType.VIDEO_GENERATION,
        ),
    )
    processing = aliased(Task)
    owner_has_processing_generation = exists().where(
        processing.owner_user_id == Task.owner_user_id,
        processing.status == TaskStatus.PROCESSING,
        or_(
            processing.required_capability == FINAL_CAPABILITY,
            and_(
                processing.required_capability.is_(None),
                processing.task_type == TaskType.VIDEO_GENERATION,
            ),
        ),
    )
    final_available = and_(
        final_generation,
        Task.status == TaskStatus.PENDING,
        ~owner_has_processing_generation,
    )
    if worker_snapshot.active_tasks >= worker_snapshot.max_concurrency:
        final_available = false()
    candidate_status = or_(
        final_available,
        and_(~final_generation, available_status),
    )

    task_result = await db.execute(
        select(Task).where(
            and_(
                candidate_status,
                capability_filter,
                vram_filter,
                Task.cancel_requested.is_(False)
            )
        ).order_by(Task.original_queued_at.asc(), Task.id.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    task = task_result.scalar_one_or_none()

    if not task:
        return None

    # 3. 锁定所有相关 Worker（升序 worker_id 顺序）并重新验证
    old_worker_id = task.worker_id
    is_reclaim = task.status == TaskStatus.PROCESSING and old_worker_id is not None

    # 收集需要锁定的 worker_id 并排序
    worker_ids_to_lock = [worker_id]
    if is_reclaim and old_worker_id is not None and old_worker_id != worker_id:
        worker_ids_to_lock.append(old_worker_id)
    worker_ids_to_lock = sorted(set(worker_ids_to_lock))

    # 按升序锁定所有 Worker
    locked_workers = {}
    for wid in worker_ids_to_lock:
        result = await db.execute(
            select(Worker).where(Worker.worker_id == wid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        worker_obj = result.scalar_one_or_none()
        if worker_obj:
            locked_workers[wid] = worker_obj

    # 重新验证当前 Worker
    current_worker = locked_workers.get(worker_id)
    if not current_worker:
        await db.rollback()
        return None

    # 验证 Worker 状态未变化
    if not current_worker.enabled:
        await db.rollback()
        return None

    # 重新验证能力和 VRAM
    current_capabilities = json.loads(current_worker.capabilities_json)

    # 验证声明的能力仍然有效（如果提供了）
    if claim_capabilities is not None:
        for cap in claim_capabilities:
            if cap not in current_capabilities:
                await db.rollback()
                return None
        effective_capabilities = claim_capabilities
    else:
        effective_capabilities = current_capabilities

    required_capability = task.required_capability
    if required_capability is None and task.task_type == TaskType.VIDEO_GENERATION:
        required_capability = "video_generation"

    # 验证任务要求的能力在有效能力集中
    if required_capability not in effective_capabilities:
        await db.rollback()
        return None

    if task.required_vram_mib and task.required_vram_mib > current_worker.available_vram_mib:
        await db.rollback()
        return None

    # 重新验证并发限制
    if not is_reclaim or old_worker_id != worker_id:
        if current_worker.active_tasks >= current_worker.max_concurrency:
            await db.rollback()
            return None

    # 4. 原子分配 - 使用 CAS 确保任务状态未被其他事务修改
    old_lease_token = task.lease_token

    lease_token = generate_lease_token()
    new_lease_expires_at = now + timedelta(seconds=lease_duration_seconds)
    new_started_at = task.started_at if task.started_at else now

    # 构建条件 UPDATE：仅当任务状态未被修改时才更新
    if task.status == TaskStatus.PENDING:
        # Pending 任务：要求仍为 pending 且 cancel_requested 仍为 False
        cas_update = (
            update(Task)
            .where(
                Task.id == task.id,
                Task.status == TaskStatus.PENDING,
                Task.cancel_requested.is_(False)
            )
            .values(
                status=TaskStatus.PROCESSING,
                worker_id=worker_id,
                lease_token=lease_token,
                lease_expires_at=new_lease_expires_at,
                started_at=new_started_at
            )
        )
    else:
        # 过期 processing 任务：要求仍为 processing、租约仍过期、worker_id 和 lease_token 未变
        cas_update = (
            update(Task)
            .where(
                Task.id == task.id,
                Task.status == TaskStatus.PROCESSING,
                Task.lease_expires_at == task.lease_expires_at,
                Task.worker_id == old_worker_id,
                Task.lease_token == old_lease_token,
                Task.cancel_requested.is_(False)
            )
            .values(
                worker_id=worker_id,
                lease_token=lease_token,
                lease_expires_at=new_lease_expires_at
            )
        )

    cas_result = await db.execute(cas_update)

    # 如果 CAS 失败（rowcount != 1），说明任务已被其他事务修改
    if cas_result.rowcount != 1:
        await db.rollback()
        return None

    # CAS 成功，更新计数器
    if is_reclaim and old_worker_id is not None and old_worker_id != worker_id:
        # 不同 Worker 之间的租约转移：旧 Worker 减少计数
        old_worker = locked_workers.get(old_worker_id)
        if old_worker and old_worker.active_tasks > 0:
            old_worker.active_tasks -= 1

    # 增加活跃任务计数（仅当不是同一 Worker 重新认领时）
    if not is_reclaim or old_worker_id != worker_id:
        current_worker.active_tasks += 1
    current_worker.last_seen_at = now

    await db.commit()

    # 刷新任务以获取最新状态
    await db.refresh(task)

    return (task, lease_token)
