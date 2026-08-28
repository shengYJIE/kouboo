"""Admission and queue facts for final video generation."""
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from statistics import median

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.task import Task, TaskStatus, TaskType


FINAL_CAPABILITY = "video_generation"
GLOBAL_ACTIVE_LIMIT = 20
USER_ACTIVE_LIMIT = 2
MAX_RETRIES = 1
ADMISSION_LOCK_KEY = 0x4B4F55424F4F
ACTIVE_STATUSES = (TaskStatus.PENDING, TaskStatus.PROCESSING)


class QueueLimitError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class QueueSnapshot:
    queue_position: int | None
    ahead_count: int | None
    estimated_wait_seconds: int | None


async def _lock_admission(db: AsyncSession) -> None:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        # ponytail: one global lock fits today's submission volume; shard only after measurement.
        await db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": ADMISSION_LOCK_KEY},
        )


async def enqueue_generation(
    db: AsyncSession,
    *,
    owner_user_id: int,
    payload: dict,
    idempotency_key: str | None = None,
    commit: bool = True,
) -> Task:
    await _lock_admission(db)
    if idempotency_key:
        existing = await db.scalar(
            select(Task).where(
                Task.owner_user_id == owner_user_id,
                Task.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            if commit:
                await db.commit()
            return existing

    active_filters = (
        Task.required_capability == FINAL_CAPABILITY,
        Task.status.in_(ACTIVE_STATUSES),
    )
    user_count = await db.scalar(
        select(func.count(Task.id)).where(
            *active_filters,
            Task.owner_user_id == owner_user_id,
        )
    )
    if int(user_count or 0) >= USER_ACTIVE_LIMIT:
        await db.rollback()
        raise QueueLimitError("USER_QUEUE_LIMIT")

    global_count = await db.scalar(select(func.count(Task.id)).where(*active_filters))
    if int(global_count or 0) >= GLOBAL_ACTIVE_LIMIT:
        await db.rollback()
        raise QueueLimitError("QUEUE_FULL")

    task = Task(
        owner_user_id=owner_user_id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability=FINAL_CAPABILITY,
        idempotency_key=idempotency_key,
        input_data=json.dumps(payload, ensure_ascii=False),
        output_data=None,
        error_message=None,
        progress=0,
        retry_count=0,
        original_queued_at=datetime.now(timezone.utc),
        stage="queued",
        stage_progress=0,
        started_at=None,
        completed_at=None,
    )
    db.add(task)
    await db.flush()
    if commit:
        await db.commit()
    return task


async def queue_snapshot(db: AsyncSession, task: Task) -> QueueSnapshot:
    if task.required_capability != FINAL_CAPABILITY or task.status != TaskStatus.PENDING:
        return QueueSnapshot(None, None, None)

    ahead_count = int(
        await db.scalar(
            select(func.count(Task.id)).where(
                Task.required_capability == FINAL_CAPABILITY,
                Task.status == TaskStatus.PENDING,
                or_(
                    Task.original_queued_at < task.original_queued_at,
                    and_(
                        Task.original_queued_at == task.original_queued_at,
                        Task.id < task.id,
                    ),
                ),
            )
        )
        or 0
    )

    completed = await db.scalars(
        select(Task)
        .where(
            Task.required_capability == FINAL_CAPABILITY,
            Task.status == TaskStatus.COMPLETED,
            Task.started_at.is_not(None),
            Task.completed_at.is_not(None),
            Task.output_data.is_not(None),
        )
        .order_by(Task.completed_at.desc())
        .limit(20)
    )
    elapsed_seconds: list[float] = []
    for sample in completed:
        try:
            duration_ms = json.loads(sample.output_data or "{}").get("duration_ms")
        except (json.JSONDecodeError, AttributeError):
            continue
        if not isinstance(duration_ms, (int, float)) or duration_ms <= 0:
            continue
        started_at = sample.started_at
        completed_at = sample.completed_at
        if started_at is None or completed_at is None:
            continue
        elapsed = (completed_at - started_at).total_seconds()
        if elapsed > 0:
            elapsed_seconds.append(elapsed)

    estimated_wait = None
    if len(elapsed_seconds) >= 3:
        estimated_wait = round(median(elapsed_seconds) * ahead_count)
    return QueueSnapshot(ahead_count + 1, ahead_count, estimated_wait)
