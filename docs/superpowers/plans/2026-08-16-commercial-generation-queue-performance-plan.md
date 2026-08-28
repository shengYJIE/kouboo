# Kouboo 商业生成队列与性能优化实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不改变已验收模型、媒体质量和移动端主流程的前提下，实现 PostgreSQL 严格 FIFO 商业生成队列、单 RTX 安全串行执行、真实阶段进度、一次基础设施重试和满足 P50/P95 SLA 的统一候选版本。

**Architecture:** 复用现有 `tasks` 表、租约、心跳和 `SKIP LOCKED`，用一个 PostgreSQL 事务级 advisory lock 原子执行幂等检查、20/2 容量检查和入队；最终生成按 `original_queued_at ASC, id ASC` 认领，RTX 仍只运行一个完整任务。Worker 上报白名单阶段和阶段进度，后端换算总进度并动态计算队列位置；Flutter 只展示服务端事实。性能优化严格按 batch 16/24/32 A/B → 数字人预处理缓存 → 已证实的重复媒体处理消除顺序进行，达到 SLA 即停止。

**Tech Stack:** Python 3.11、FastAPI、SQLAlchemy 2、PostgreSQL 16、Alembic、pytest、PyTorch/ONNX Runtime、FFmpeg、Flutter/Dart、Android、阿里云 OSS。

---

## 执行约束、依赖图与冲突边界

实施复杂度为“大型跨模块变更”。按仓库 `AGENTS.md`，执行阶段使用 `terminal-agent-team`，最多两个代码 Agent 并行，每个代码作者在项目外的独立 Git worktree 工作；作者不能是唯一审查者。主代理只负责架构、集成、复核和硬闸门。

```text
T1 统一基线和迁移 head 审计
 ├─> T2 Task 模型、迁移、schema 与响应合同
 └─> T3 PostgreSQL 原子准入、容量、幂等和 FIFO（依赖 T2）

T3 ─> T4 认领、取消、租约恢复和一次重试
T2 ─> T5 Worker 阶段、错误分类和健康数据
T3 + T4 + T5 ─> T6 Flutter 队列/阶段/生命周期轮询
T3 + T4 + T5 ─> T7 监控命令和日志证据
T5 ─> T8 batch 16/24/32 基准工具
T2…T8 ─> T9 统一集成、独立审查和本地矩阵
T9 ─> T10 ECS green 与独立 PostgreSQL 硬闸门
T10 ─> T11 RTX 隔离 A/B、真实 FIFO、故障注入和 SLA
T11 ─> T12 Android 真机 E2E 与生产切换候选报告
```

文件所有权如下，禁止两个 Agent 同时修改同一文件：

- 后端 Agent：`backend/app/models/task.py`、`backend/app/schemas/task.py`、`backend/app/schemas/project.py`、`backend/app/services/generation_queue.py`、`backend/app/services/task_dispatcher.py`、`backend/app/api/tasks.py`、`backend/app/api/projects.py`、`backend/app/api/worker.py`、`backend/app/maintenance.py`、新 Alembic 迁移及后端测试。
- Worker Agent：`gpu_worker/worker/failures.py`、`config.py`、`runner.py`、`storage.py`、`task_handlers.py`、`generation.py`、`health.py`、LstmSync adapter/probe 及 Worker 测试。
- Flutter Agent 在 T2–T5 合同稳定后单独开始：`mobile/lib/features/projects/project_service.dart`、`mobile/lib/features/prototype/prototype_state.dart`、`prototype_generation_pages.dart` 及对应测试。
- 集成阶段才修改 release 清单、部署记录或验收脚本；开发 Agent 不修改 ECS、RTX、Caddy、生产数据库和 Android 签名配置。

## Task 1：建立统一候选 integration worktree 并审计迁移链

**Files:**
- Read: `backend/migrations/versions/*.py`
- Read: `docs/superpowers/specs/2026-08-16-commercial-generation-queue-performance-design.md`
- Read: `docs/superpowers/plans/2026-08-16-commercial-generation-queue-performance-plan.md`

- [ ] **Step 1：确认三个工作树和候选提交，不触碰未提交文件**

Run:

```powershell
git -C D:\kouboo status --short
git -C D:\AI-Agent-Workspaces\kouboo\worktrees\six-root-fixes status --short
git -C D:\kouboo\.worktrees\commercial-generation-queue-design status --short
git -C D:\AI-Agent-Workspaces\kouboo\worktrees\six-root-fixes show -s --format='%H %s' b8617dd
```

Expected: `b8617ddff7614f1b860062854bfc81a9c78d3ff2` 可读取；任何已有修改只记录，不清理、不覆盖、不暂存。

- [ ] **Step 2：从提交对象创建项目外独立 integration worktree**

Run:

```powershell
git -C D:\kouboo worktree add D:\AI-Agent-Workspaces\kouboo\worktrees\commercial-generation-queue-integration -b codex/commercial-generation-queue-integration b8617ddff7614f1b860062854bfc81a9c78d3ff2
git -C D:\AI-Agent-Workspaces\kouboo\worktrees\commercial-generation-queue-integration status --short
```

Expected: 新 worktree 干净，分支为 `codex/commercial-generation-queue-integration`。

- [ ] **Step 3：把已批准规格和计划文档提交引入统一基线**

Run:

```powershell
git -C D:\AI-Agent-Workspaces\kouboo\worktrees\commercial-generation-queue-integration cherry-pick 4579e9645c60f2a53b1c6207d562a6afc4b1debb
$planCommit = git -C D:\kouboo\.worktrees\commercial-generation-queue-design log -1 --format=%H -- docs/superpowers/plans/2026-08-16-commercial-generation-queue-performance-plan.md
git -C D:\AI-Agent-Workspaces\kouboo\worktrees\commercial-generation-queue-integration cherry-pick $planCommit
```

Expected: 两个 cherry-pick 成功且只引入两份文档。

- [ ] **Step 4：审计唯一 Alembic head，禁止猜测父版本**

Run:

```powershell
Set-Location D:\AI-Agent-Workspaces\kouboo\worktrees\commercial-generation-queue-integration\backend
python -m alembic heads
python -m alembic history --verbose
```

Expected: 唯一 head 是 `m0n1o2p3q456`；若不是，停止实施并先修订计划，不生成迁移。

- [ ] **Step 5：记录基线证据**

Run:

```powershell
git status --short
git log -3 --oneline
git diff b8617ddff7614f1b860062854bfc81a9c78d3ff2 --stat
```

Expected: 仅有已批准文档差异，无代码差异。

## Task 2：新增最小任务字段、迁移和 API 合同

**Files:**
- Modify: `backend/app/models/task.py`
- Modify: `backend/app/schemas/task.py`
- Modify: `backend/app/schemas/project.py`
- Create: `backend/migrations/versions/n1o2p3q4r567_add_generation_queue_contract.py`
- Modify: `backend/tests/test_migrations.py`
- Modify: `backend/tests/test_tasks.py`

- [ ] **Step 1：先写模型和 schema 失败测试**

在 `backend/tests/test_tasks.py` 增加：

```python
def test_task_response_accepts_generation_queue_contract():
    now = datetime.now(timezone.utc)
    response = TaskResponse.model_validate({
        "id": 7,
        "owner_user_id": 3,
        "task_type": "video_generation",
        "status": "pending",
        "progress": 0,
        "input_data": "{}",
        "output_data": None,
        "error_message": None,
        "retry_count": 0,
        "queue_position": 2,
        "ahead_count": 1,
        "estimated_wait_seconds": 240,
        "stage": "queued",
        "stage_progress": 0,
        "max_retries": 1,
        "queued_at": now,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    })
    assert response.queue_position == 2
    assert response.queued_at == now
    assert response.max_retries == 1


def test_task_heartbeat_rejects_unknown_stage():
    with pytest.raises(ValidationError):
        TaskHeartbeatRequest(
            worker_id="rtx-1",
            lease_token="lease",
            progress=10,
            stage="invented",
            stage_progress=50,
        )
```

- [ ] **Step 2：运行定点测试，确认先失败**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_tasks.py -k 'queue_contract or unknown_stage' -q
```

Expected: FAIL，缺少队列字段和阶段校验。

- [ ] **Step 3：在模型和 schema 中加入白名单字段**

在 `backend/app/models/task.py` 的 `Task` 上增加：

```python
from sqlalchemy import func

original_queued_at: Mapped[datetime] = mapped_column(
    DateTime(timezone=True),
    nullable=False,
    default=lambda: datetime.now(timezone.utc),
    server_default=func.now(),
)
stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
stage_progress: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
```

在 `backend/app/schemas/task.py` 定义并复用：

```python
from typing import Any, Literal

GenerationStage = Literal[
    "queued", "resources", "speech", "lipsync", "render", "finalize",
    "retrying", "completed", "failed", "cancelled",
]

class TaskResponse(BaseModel):
    # 保留现有字段
    queue_position: int | None = None
    ahead_count: int | None = None
    estimated_wait_seconds: int | None = None
    stage: GenerationStage | None = None
    stage_progress: int = Field(default=0, ge=0, le=100)
    max_retries: int = 1
    queued_at: datetime

class TaskHeartbeatRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=255)
    lease_token: str = Field(min_length=1)
    progress: int | None = Field(default=None, ge=0, le=100)
    stage: GenerationStage | None = None
    stage_progress: int | None = Field(default=None, ge=0, le=100)
    available_vram_mib: int | None = Field(default=None, ge=0)
    lease_duration_seconds: int = Field(default=300, ge=60, le=3600)

class TaskFailRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=255)
    lease_token: str = Field(min_length=1)
    error_message: str = Field(min_length=1, max_length=2000)
    error_code: str = Field(min_length=1, max_length=64)
    retryable: bool
```

在 `ProjectGenerateRequest` 增加可选幂等键：

```python
idempotency_key: str | None = Field(default=None, min_length=1, max_length=255)
```

- [ ] **Step 4：写迁移结构失败测试**

在 `backend/tests/test_migrations.py` 增加读取迁移模块的测试，断言：

```python
def test_generation_queue_migration_follows_current_head():
    module = importlib.import_module(
        "migrations.versions.n1o2p3q4r567_add_generation_queue_contract"
    )
    assert module.down_revision == "m0n1o2p3q456"
    assert module.revision == "n1o2p3q4r567"
```

- [ ] **Step 5：实现可升级、可降级的唯一迁移**

创建 `backend/migrations/versions/n1o2p3q4r567_add_generation_queue_contract.py`：

```python
"""add generation queue contract

Revision ID: n1o2p3q4r567
Revises: m0n1o2p3q456
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "n1o2p3q4r567"
down_revision: Union[str, None] = "m0n1o2p3q456"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("original_queued_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("stage", sa.String(length=32), nullable=True))
        batch.add_column(
            sa.Column("stage_progress", sa.Integer(), server_default="0", nullable=False)
        )
    op.execute("UPDATE tasks SET original_queued_at = created_at WHERE original_queued_at IS NULL")
    with op.batch_alter_table("tasks") as batch:
        batch.alter_column("original_queued_at", nullable=False)
        batch.create_check_constraint(
            "ck_tasks_stage_progress_range", "stage_progress BETWEEN 0 AND 100"
        )
    op.create_index(
        "ix_tasks_generation_fifo",
        "tasks",
        ["original_queued_at", "id"],
        postgresql_where=sa.text(
            "required_capability = 'video_generation' AND status = 'PENDING'"
        ),
        sqlite_where=sa.text(
            "required_capability = 'video_generation' AND status = 'PENDING'"
        ),
    )
    op.create_index(
        "ix_tasks_generation_owner_active",
        "tasks",
        ["owner_user_id", "status"],
        postgresql_where=sa.text(
            "required_capability = 'video_generation' "
            "AND status IN ('PENDING', 'PROCESSING')"
        ),
        sqlite_where=sa.text(
            "required_capability = 'video_generation' "
            "AND status IN ('PENDING', 'PROCESSING')"
        ),
    )


def downgrade() -> None:
    op.drop_index("ix_tasks_generation_owner_active", table_name="tasks")
    op.drop_index("ix_tasks_generation_fifo", table_name="tasks")
    with op.batch_alter_table("tasks") as batch:
        batch.drop_constraint("ck_tasks_stage_progress_range", type_="check")
        batch.drop_column("stage_progress")
        batch.drop_column("stage")
        batch.drop_column("original_queued_at")
```

注意：SQLAlchemy `Enum(..., native_enum=False)` 当前持久化枚举名称，因此索引谓词必须使用 `PENDING/PROCESSING`，不能写成小写值。

- [ ] **Step 6：运行定点测试并提交**

Run:

```powershell
python -m pytest tests/test_tasks.py tests/test_migrations.py -q
git add backend/app/models/task.py backend/app/schemas/task.py backend/app/schemas/project.py backend/migrations/versions/n1o2p3q4r567_add_generation_queue_contract.py backend/tests/test_tasks.py backend/tests/test_migrations.py
git commit -m "feat(backend): add generation queue contract"
```

Expected: 测试 PASS；提交只含所列文件。

## Task 3：实现 PostgreSQL 原子准入、幂等和动态队列快照

**Files:**
- Create: `backend/app/services/generation_queue.py`
- Modify: `backend/app/services/task_dispatcher.py`
- Modify: `backend/app/projects/generation_service.py`
- Modify: `backend/app/api/tasks.py`
- Modify: `backend/app/api/projects.py`
- Modify: `backend/pyproject.toml`
- Modify: `backend/tests/projects/test_task_dispatch.py`
- Modify: `backend/tests/test_tasks.py`
- Create: `backend/tests/test_generation_queue_postgres.py`

- [ ] **Step 1：写服务级失败测试：幂等优先、用户 2、全局 20**

测试使用真实 PostgreSQL fixture，不使用 SQLite 替代并发断言。核心断言：

```python
@pytest.mark.postgres
async def test_generation_admission_is_idempotent_before_capacity(pg_session, user):
    first = await enqueue_generation(
        pg_session, owner_user_id=user.id, payload={"project_id": 1},
        idempotency_key="same-request",
    )
    second = await enqueue_generation(
        pg_session, owner_user_id=user.id, payload={"project_id": 1},
        idempotency_key="same-request",
    )
    assert second.id == first.id
    assert await pg_session.scalar(select(func.count(Task.id))) == 1


@pytest.mark.postgres
async def test_same_user_third_active_generation_is_rejected(pg_session, user):
    await enqueue_generation(pg_session, owner_user_id=user.id, payload={"n": 1})
    await enqueue_generation(pg_session, owner_user_id=user.id, payload={"n": 2})
    with pytest.raises(QueueLimitError) as exc:
        await enqueue_generation(pg_session, owner_user_id=user.id, payload={"n": 3})
    assert exc.value.code == "USER_QUEUE_LIMIT"
```

- [ ] **Step 2：运行真实 PostgreSQL 定点测试，确认先失败**

Run:

```powershell
$env:TEST_DATABASE_URL='postgresql+asyncpg://kouboo:kouboo_dev_pass@127.0.0.1:5432/kouboo_dev'
python -m pytest tests/test_generation_queue_postgres.py -q -m postgres
```

Expected: FAIL，`generation_queue` 尚不存在。启动/删除测试数据库或 schema 属于数据库状态变更，执行前必须在相应硬闸门获得批准。

在 `backend/pyproject.toml` 注册严格 marker：

```toml
[tool.pytest.ini_options]
markers = [
    "postgres: requires an isolated real PostgreSQL schema",
]
```

`backend/tests/test_generation_queue_postgres.py` 使用 `TEST_DATABASE_URL`，为本次测试生成只含字母数字下划线的唯一 schema；通过 `Base.metadata.create_all` 建表，让每个并发请求使用独立 `AsyncSession`。清理只针对该测试刚生成的 schema 执行 `DROP SCHEMA ... CASCADE`，执行前再次断言名称以 `kouboo_queue_test_` 开头，绝不删除共享或生产 schema。

- [ ] **Step 3：实现最小队列服务**

创建 `backend/app/services/generation_queue.py`，保持固定常量，不引入配置系统或计数表：

```python
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from statistics import median

from sqlalchemy import func, select, text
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
        await db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADMISSION_LOCK_KEY}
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
        existing = await db.scalar(select(Task).where(
            Task.owner_user_id == owner_user_id,
            Task.idempotency_key == idempotency_key,
        ))
        if existing is not None:
            if commit:
                await db.commit()
            return existing

    active = (
        Task.required_capability == FINAL_CAPABILITY,
        Task.status.in_(ACTIVE_STATUSES),
    )
    user_count = await db.scalar(
        select(func.count(Task.id)).where(*active, Task.owner_user_id == owner_user_id)
    )
    if int(user_count or 0) >= USER_ACTIVE_LIMIT:
        await db.rollback()
        raise QueueLimitError("USER_QUEUE_LIMIT")
    global_count = await db.scalar(select(func.count(Task.id)).where(*active))
    if int(global_count or 0) >= GLOBAL_ACTIVE_LIMIT:
        await db.rollback()
        raise QueueLimitError("QUEUE_FULL")

    now = datetime.now(timezone.utc)
    task = Task(
        owner_user_id=owner_user_id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability=FINAL_CAPABILITY,
        idempotency_key=idempotency_key,
        input_data=json.dumps(payload, ensure_ascii=False),
        original_queued_at=now,
        stage="queued",
        stage_progress=0,
    )
    db.add(task)
    await db.flush()
    if commit:
        await db.commit()
        await db.refresh(task)
    return task
```

同文件实现 `queue_snapshot()`：只对 `PENDING + video_generation` 统计键更小的任务；最近 20 个成功任务从 `output_data.duration_ms` 与 `started_at/completed_at` 计算生成耗时中位数，少于 3 个有效样本返回 `None`，不得伪造等待时间。

- [ ] **Step 4：让所有最终生成入口复用同一服务**

修改 `TaskDispatcher.dispatch()`：增加 `idempotency_key: str | None = None`；当 `capability == "video_generation"` 时调用 `enqueue_generation()`，其他 ASR/rewrite/prepare 能力保留原创建路径。`GenerationService.dispatch()` 把 `request.idempotency_key` 传入 dispatcher。

修改 `POST /tasks`：只有 `request.required_capability == "video_generation"` 时调用同一队列服务；先做现有资源所有权验证。不得把 ASR、rewrite 或资源准备任务计入 20/2。

- [ ] **Step 5：映射稳定错误码并保留草稿**

在 `backend/app/api/projects.py` 和 `backend/app/api/tasks.py` 捕获：

```python
except QueueLimitError as exc:
    message = {
        "USER_QUEUE_LIMIT": "当前账号已有 2 个未完成生成任务",
        "QUEUE_FULL": "生成队列已满，请稍后重试",
    }[exc.code]
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"code": exc.code, "message": message},
    )
```

不能吞掉 `IntegrityError`；幂等竞争仍由唯一约束兜底，回滚后查询原任务。

- [ ] **Step 6：把任务详情响应改为动态快照**

将 `_user_task_response` 改为接收可选 `QueueSnapshot`，`GET /tasks/{id}` 和创建响应查询快照；列表接口不做 N+1，非详情响应的动态字段允许为 `null`。`queued_at` 始终映射 `original_queued_at`，旧任务已由迁移回填。

- [ ] **Step 7：写并发超卖测试并运行**

在真实 PostgreSQL 中用独立 session 并发验证：10 用户全接受、同用户 3 个仅 2 个、全局 21 个仅 20 个、同幂等键只创建 1 个。每个测试使用唯一 owner/idempotency 前缀并事务/独立 schema 隔离。

Run:

```powershell
python -m pytest tests/test_generation_queue_postgres.py tests/projects/test_task_dispatch.py tests/test_tasks.py -q
```

Expected: 所有容量、幂等和响应合同测试 PASS。

- [ ] **Step 8：提交后端准入变更**

```powershell
git add backend/pyproject.toml backend/app/services/generation_queue.py backend/app/services/task_dispatcher.py backend/app/projects/generation_service.py backend/app/api/tasks.py backend/app/api/projects.py backend/tests/test_generation_queue_postgres.py backend/tests/projects/test_task_dispatch.py backend/tests/test_tasks.py
git commit -m "feat(backend): enforce atomic generation queue admission"
```

## Task 4：实现严格 FIFO、单用户单处理、取消释放和一次重试

**Files:**
- Modify: `backend/app/services/task_dispatcher.py`
- Modify: `backend/app/api/worker.py`
- Modify: `backend/app/api/tasks.py`
- Modify: `backend/tests/test_scheduler.py`
- Modify: `backend/tests/test_worker.py`
- Modify: `backend/tests/test_generation_queue_postgres.py`

- [ ] **Step 1：写失败测试覆盖 FIFO、旧租约和重试**

核心测试：

```python
@pytest.mark.postgres
async def test_claim_uses_original_time_then_id(pg_session, registered_worker):
    same_time = datetime(2026, 8, 16, tzinfo=timezone.utc)
    tasks = [await make_generation(pg_session, original_queued_at=same_time) for _ in range(3)]
    claimed = [
        (await find_and_claim_task(pg_session, registered_worker.worker_id, 300))[0].id
        for _ in range(3)
    ]
    assert claimed == sorted(task.id for task in tasks)


@pytest.mark.postgres
async def test_retryable_failure_requeues_once_without_changing_fifo_key(...):
    original = task.original_queued_at
    await fail_with_current_lease(task, retryable=True, error_code="OSS_TEMPORARY")
    await pg_session.refresh(task)
    assert task.status == TaskStatus.PENDING
    assert task.retry_count == 1
    assert task.original_queued_at == original
    assert task.worker_id is None and task.lease_token is None


@pytest.mark.postgres
async def test_old_lease_cannot_complete_retried_task(...):
    old_token = first_claim.lease_token
    await expire_and_reclaim_once(...)
    response = await complete_with_token(old_token)
    assert response.status_code == 403
```

- [ ] **Step 2：确认测试先失败**

Run:

```powershell
python -m pytest tests/test_scheduler.py tests/test_worker.py tests/test_generation_queue_postgres.py -q
```

Expected: 现有 `created_at` 排序、所有失败直接终态和无限租约重领导致断言失败。

- [ ] **Step 3：修正认领排序和单用户处理约束**

在 `find_and_claim_task()` 中，最终生成 `PENDING` 候选必须：

```python
processing = aliased(Task)

.where(
    Task.required_capability == "video_generation",
    Task.status == TaskStatus.PENDING,
    ~exists().where(
        processing.owner_user_id == Task.owner_user_id,
        processing.required_capability == "video_generation",
        processing.status == TaskStatus.PROCESSING,
    ),
)
.order_by(Task.original_queued_at.asc(), Task.id.asc())
.limit(1)
.with_for_update(skip_locked=True)
```

非最终生成能力保留现有能力和 VRAM 过滤；最终生成与其他能力在同一 Worker 上仍由 `max_concurrency=1` 串行。

- [ ] **Step 4：实现一个共享的原子结算函数**

在 `backend/app/api/worker.py` 增加 `_settle_generation_attempt()`，只接受当前 `(task_id, worker_id, lease_token, PROCESSING)`。行为：

```python
if retryable and task.retry_count < 1:
    values = {
        "status": TaskStatus.PENDING,
        "stage": "retrying",
        "stage_progress": 0,
        "progress": 0,
        "retry_count": Task.retry_count + 1,
        "worker_id": None,
        "lease_token": None,
        "lease_expires_at": None,
        "started_at": None,
        "completed_at": None,
        "error_message": error_message,
    }
else:
    values = {
        "status": TaskStatus.FAILED,
        "stage": "failed",
        "completed_at": now,
        "worker_id": None,
        "lease_token": None,
        "lease_expires_at": None,
        "error_message": error_message,
    }
```

同一事务递减旧 Worker `active_tasks`。`original_queued_at` 永不写入更新列表。不可重试错误不增加 `retry_count`；第二次可重试错误保持 `retry_count == 1` 并进入 `FAILED`。

- [ ] **Step 5：把显式失败和租约过期都接到共享结算**

`POST /worker/tasks/{id}/fail` 使用 `request.retryable/error_code`。认领前循环处理过期的最终生成租约：第一次过期回 `PENDING`，第二次过期进 `FAILED`，旧 Worker 槽位在同一事务释放。旧租约 CAS 必须继续拒绝 heartbeat/complete/fail。

- [ ] **Step 6：完成和取消设置终态阶段并立即释放容量**

- `COMPLETED`：`stage="completed"`、`stage_progress=100`、`progress=100`。
- `CANCELLED`：`stage="cancelled"`、`completed_at=now`，排队取消直接释放 20/2 容量。
- 所有终态、租约清理、Worker 槽位释放在同一数据库事务。

- [ ] **Step 7：运行真实 PostgreSQL 并发与租约矩阵**

Run:

```powershell
python -m pytest tests/test_scheduler.py tests/test_worker.py tests/test_generation_queue_postgres.py -q
```

Expected: FIFO 同时戳按 ID、取消释放、一次重试、旧租约拒绝、多 claim 不重复和跨任务隔离全部 PASS。

- [ ] **Step 8：提交调度和恢复变更**

```powershell
git add backend/app/services/task_dispatcher.py backend/app/api/worker.py backend/app/api/tasks.py backend/tests/test_scheduler.py backend/tests/test_worker.py backend/tests/test_generation_queue_postgres.py
git commit -m "feat(backend): preserve fifo across one safe retry"
```

## Task 5：让 Worker 上报真实阶段、错误类型和实时显存

**Files:**
- Create: `gpu_worker/worker/failures.py`
- Modify: `gpu_worker/worker/config.py`
- Modify: `gpu_worker/worker/runner.py`
- Modify: `gpu_worker/worker/storage.py`
- Modify: `gpu_worker/worker/task_handlers.py`
- Modify: `gpu_worker/worker/generation.py`
- Modify: `gpu_worker/worker/health.py`
- Modify: `gpu_worker/tests/test_runner.py`
- Modify: `gpu_worker/tests/test_storage.py`
- Modify: `gpu_worker/tests/test_task_handlers.py`

- [ ] **Step 1：写阶段、错误和心跳失败测试**

在 Worker 测试中增加：

```python
def test_classify_failure_only_retries_explicit_infrastructure_errors():
    retryable = classify_failure(RetryableTaskError("OSS_TEMPORARY", "upload timeout"))
    permanent = classify_failure(ValueError("avatar_asset_id must be positive"))
    assert retryable == FailureReport("OSS_TEMPORARY", True, "upload timeout")
    assert permanent.retryable is False


@pytest.mark.asyncio
async def test_heartbeat_sends_real_stage_and_free_vram(worker, httpx_mock):
    worker.current_stage = "lipsync"
    worker.current_stage_progress = 40
    worker.free_vram_mib = lambda: 6144
    await worker._heartbeat_once()
    body = httpx_mock.get_request().json()
    assert body["stage"] == "lipsync"
    assert body["stage_progress"] == 40
    assert body["available_vram_mib"] == 6144


def test_generation_stage_never_advances_from_elapsed_time():
    runner = make_runner()
    runner._set_stage("speech", 25)
    assert (runner.current_stage, runner.current_stage_progress) == ("speech", 25)
```

- [ ] **Step 2：运行定点测试确认失败**

Run:

```powershell
Set-Location gpu_worker
python -m pytest tests/test_runner.py tests/test_storage.py tests/test_task_handlers.py -q
```

Expected: FAIL，尚无 `FailureReport`、阶段心跳和实时显存字段。

- [ ] **Step 3：定义显式错误边界，不按错误文本猜测**

创建 `gpu_worker/worker/failures.py`：

```python
from dataclasses import dataclass


class RetryableTaskError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class PermanentTaskError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class FailureReport:
    error_code: str
    retryable: bool
    message: str


def classify_failure(error: Exception) -> FailureReport:
    if isinstance(error, RetryableTaskError):
        return FailureReport(error.code, True, str(error))
    if isinstance(error, PermanentTaskError):
        return FailureReport(error.code, False, str(error))
    if isinstance(error, ValueError):
        return FailureReport("INVALID_INPUT", False, str(error))
    return FailureReport("GENERATION_FAILED", False, str(error))
```

在存储和 HTTP 基础设施边界把连接超时、连接中断、OSS 429/5xx、botocore endpoint/timeout 包装为 `RetryableTaskError`；OSS 401/403/404、非法资源、TTS 内容不符和媒体质量失败包装为 `PermanentTaskError`。不得把所有 `RuntimeError` 自动重试。

- [ ] **Step 4：为最终生成增加独立阶段回调**

`HandlerContext` 保留旧 `progress_update(int)` 供非最终生成能力使用，新增：

```python
stage_update: Callable[[str, int], None] | None = None
self.stage_update = stage_update or (lambda _stage, _progress: None)
```

`runner.py` 增加：

```python
def _set_stage(self, stage: str, progress: int) -> None:
    self.current_stage = stage
    self.current_stage_progress = max(0, min(int(progress), 100))
```

开始新任务时重置为 `queued/0`；完成、失败、取消后清理当前任务状态，不能带入下一个任务。

- [ ] **Step 5：在真实工作完成点上报阶段**

`generation.py` 只在实际工作完成时调用：

```python
ctx.stage_update("resources", downloaded_count * 100 // required_download_count)
ctx.stage_update("speech", completed_tts_segments * 100 // len(tts_segments))
ctx.stage_update("lipsync", completed_lipsync_segments * 100 // total_segments)
ctx.stage_update("render", completed_render_steps * 100 // total_render_steps)
ctx.stage_update("finalize", completed_finalize_steps * 100 // total_finalize_steps)
```

字幕/全屏素材/最终 `libx264` 渲染属于 `render`；完整解码、A/V 校验、预览和 OSS 上传属于 `finalize`。移除最终生成路径中仅按旧整数区间推断阶段的代码；不增加任何基于时钟的进度。

- [ ] **Step 6：心跳上报阶段和实时显存**

`runner.py` 每次 heartbeat 调用现有 `nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits` 读取空闲显存；读取失败传 `null`，不得用启动时静态总量冒充实时空闲量。请求体：

```python
{
    "worker_id": self.config.worker_id,
    "lease_token": self.current_lease_token,
    "progress": self.current_progress,
    "stage": self.current_stage,
    "stage_progress": self.current_stage_progress,
    "available_vram_mib": detect_free_vram_mib(),
    "lease_duration_seconds": self.config.lease_duration,
}
```

后端 heartbeat 用白名单阶段映射总进度：`resources 5–10`、`speech 10–30`、`lipsync 30–80`、`render 80–95`、`finalize 95–99`；`completed` 只能由 complete endpoint 写为 100。若旧 Worker 未传阶段，才兼容使用其 `progress`。

- [ ] **Step 7：降低正式心跳间隔并保留安全租约**

把 `HEARTBEAT_INTERVAL` 默认值从 60 改为 15 秒，校验 `5 <= heartbeat_interval <= lease_duration / 3`；正式部署清单固定为 10–15 秒，租约仍为 300 秒。

- [ ] **Step 8：失败报告携带结构化字段**

`runner._fail_task()` 改为接收 `FailureReport` 并发送：

```python
{
    "worker_id": self.config.worker_id,
    "lease_token": self.current_lease_token,
    "error_message": report.message[:2000],
    "error_code": report.error_code,
    "retryable": report.retryable,
}
```

Worker 本身报告失败请求的网络失败不创建本地第二个任务；租约到期由后端的 Task 4 路径统一恢复。

- [ ] **Step 9：health 暴露只读实时资源**

`build_health()` 在原有 ready/capabilities 字段上增加：

```python
"free_vram_mib": detect_free_vram_mib(),
"active_task_id": runtime_state.current_task_id,
"stage": runtime_state.current_stage,
"stage_progress": runtime_state.current_stage_progress,
```

不得返回 endpoint 凭证、AccessKey、JWT、预签名 URL、用户原始文案或媒体路径。

- [ ] **Step 10：运行 Worker 测试并提交**

Run:

```powershell
python -m pytest tests/test_runner.py tests/test_storage.py tests/test_task_handlers.py tests/test_worker_protocol.py -q
git add gpu_worker/worker/failures.py gpu_worker/worker/config.py gpu_worker/worker/runner.py gpu_worker/worker/storage.py gpu_worker/worker/task_handlers.py gpu_worker/worker/generation.py gpu_worker/worker/health.py gpu_worker/tests/test_runner.py gpu_worker/tests/test_storage.py gpu_worker/tests/test_task_handlers.py gpu_worker/tests/test_worker_protocol.py
git commit -m "feat(worker): report real generation stages and retryability"
```

Expected: 测试 PASS；未修改模型质量、分辨率、帧率、字幕、全屏素材或编码路径。

## Task 6：Flutter 展示真实队列和阶段，安全处理前后台轮询

**Files:**
- Modify: `mobile/lib/features/projects/project_service.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_generation_pages.dart`
- Modify: `mobile/test/projects/project_service_test.dart`
- Modify: `mobile/test/prototype/prototype_generation_test.dart`
- Modify: `mobile/test/prototype/prototype_remote_coordinator_test.dart`

- [ ] **Step 1：先写 JSON 合同和 UI 失败测试**

```dart
test('parses queue stage retry and timestamps', () {
  final task = GenerationTask.fromJson({
    'id': 9,
    'status': 'pending',
    'progress': 0,
    'input_data': '{"project_id":60}',
    'queue_position': 3,
    'ahead_count': 2,
    'estimated_wait_seconds': null,
    'stage': 'queued',
    'stage_progress': 0,
    'retry_count': 0,
    'max_retries': 1,
    'queued_at': '2026-08-16T10:00:00Z',
    'created_at': '2026-08-16T10:00:00Z',
  });
  expect(task.queuePosition, 3);
  expect(task.stage, 'queued');
  expect(task.estimatedWaitSeconds, isNull);
});

testWidgets('queued task shows position and unknown estimate without fake progress',
    (tester) async {
  await pumpGeneration(tester, queuePosition: 3, aheadCount: 2, estimate: null);
  expect(find.text('当前第 3 位'), findsOneWidget);
  expect(find.text('前方 2 个任务'), findsOneWidget);
  expect(find.text('正在估算'), findsOneWidget);
});
```

- [ ] **Step 2：运行定点 Flutter 测试确认失败**

Run:

```powershell
Set-Location mobile
flutter test test/projects/project_service_test.dart test/prototype/prototype_generation_test.dart test/prototype/prototype_remote_coordinator_test.dart
```

Expected: FAIL，模型和页面尚无队列字段。

- [ ] **Step 3：扩展 GenerationTask 和 PrototypeGeneration**

两者增加同名字段：

```dart
final int? queuePosition;
final int? aheadCount;
final int? estimatedWaitSeconds;
final String? stage;
final int stageProgress;
final int retryCount;
final int maxRetries;
final DateTime queuedAt;
final DateTime? startedAt;
final DateTime? completedAt;
```

`fromJson` 对新增字段全部容错；旧后端没有字段时使用 `createdAt` 作为 `queuedAt`，阶段根据终态降级显示，不得让解析异常中断轮询。

- [ ] **Step 4：让每次生成提交拥有一个稳定幂等键**

`ProjectGenerateRequest` 增加 `idempotencyKey` 并序列化为 `idempotency_key`。一次按钮提交生成一个 UUID，自动重试 HTTP 请求时复用同一个键；开始全新制作时才生成新键。不得因 `USER_QUEUE_LIMIT/QUEUE_FULL` 清空 draft。

- [ ] **Step 5：删除远程生成路径的假阶段推断**

把：

```dart
stage: generationStageLabel(task.progress),
```

替换为服务端阶段标签：

```dart
const labels = {
  'queued': '等待算力',
  'resources': '下载并校验资源',
  'speech': '生成并校验语音',
  'lipsync': '同步数字人口型',
  'render': '合成字幕和全屏素材',
  'finalize': '校验并上传成品',
  'retrying': '正在自动重试',
};
stage: labels[task.stage] ?? task.errorMessage ?? '处理中',
```

离线视觉原型的本地 Timer 可以保留；`remoteMode == true` 时不得调用它。

- [ ] **Step 6：实现一个轮询循环和前后台节流**

`ProjectService.pollGenerationTask()` 增加 `Duration Function()? nextInterval` 和可注入 `wait`，每轮读取当前间隔：前台 3 秒、后台 15 秒。`PrototypeGenerationPage` 用 Flutter 原生 `AppLifecycleListener` 通知 store；回到前台时唤醒当前等待并立即 GET 一次，但不能启动第二个轮询循环。

页面 `dispose()` 必须：

```dart
_lifecycleListener.dispose();
ref.read(prototypeStoreProvider.notifier).detachGenerationView();
super.dispose();
```

所有异步 UI 更新前检查 `mounted` 或由仍存活的 store 处理；不得在已销毁页面导航或弹窗。

- [ ] **Step 7：展示队列、重试和真实阶段**

- `pending`：显示“当前第 N 位”“前方 N 个任务”；估时空值显示“正在估算”。
- `retrying`：显示“正在自动重试 1/1”，同一任务卡不新增项目。
- `processing`：显示服务端阶段与总进度，不做时钟插值。
- `USER_QUEUE_LIMIT`：显示“当前账号已有 2 个未完成生成任务”。
- `QUEUE_FULL`：显示“生成队列已满，请稍后重试”。

- [ ] **Step 8：保护完成后列表立即刷新回归**

测试断言任务变 `completed` 后恰好调用一次 `loadRemoteLibraries()`，新成品按服务端时间排到顶部，无需退出 App；历史成品仍可进入、播放和保存。

- [ ] **Step 9：运行 Flutter 静态检查和测试并提交**

Run:

```powershell
flutter analyze
flutter test test/projects/project_service_test.dart test/prototype/prototype_generation_test.dart test/prototype/prototype_remote_coordinator_test.dart
git add mobile/lib/features/projects/project_service.dart mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/pages/prototype_generation_pages.dart mobile/test/projects/project_service_test.dart mobile/test/prototype/prototype_generation_test.dart mobile/test/prototype/prototype_remote_coordinator_test.dart
git commit -m "feat(mobile): show server queue and generation stages"
```

## Task 7：增加无新平台依赖的队列状态和告警证据

**Files:**
- Modify: `backend/app/maintenance.py`
- Create: `backend/tests/test_generation_queue_status.py`
- Modify: `backend/app/api/worker.py`
- Modify: `backend/tests/test_worker.py`

- [ ] **Step 1：写 maintenance 输出失败测试**

```python
@pytest.mark.asyncio
async def test_generation_queue_status_reports_required_metrics(db):
    result = await run_generation_queue_status_command(db=db, now=NOW)
    assert result.exit_code == 0
    assert set(result.summary) == {
        "queue_depth", "oldest_wait_seconds", "recent_failure_rate",
        "p50_realtime_factor", "p95_realtime_factor", "stale_workers",
        "alerts",
    }
```

- [ ] **Step 2：实现只读 `generation-queue-status` 子命令**

复用现有 `MaintenanceResult`。查询：

- 当前 final generation `PENDING` 深度；
- 最老 `original_queued_at` 等待秒数；
- 最近 20 个终态的失败率；
- 最近成功任务 `output_data.duration_ms` 的 P50/P95 实时系数；P95 使用 nearest-rank；
- `Worker.last_seen_at < now - 30s` 的 Worker；
- 触发阈值：深度 15、最老等待 900 秒、失败率 5%、P95 3.0、Worker 30 秒。

命令只输出 JSON 数值和 ID，不输出凭证、预签名 URL、原始文案或媒体内容。

“队列深度连续 5 分钟达到 15”由现有日志告警规则对该命令的分钟级输出做 5 个连续窗口判断；单次命令不在数据库增加告警状态表。Worker `/health.free_vram_mib < 2048` 由同一现有健康采集规则告警。

- [ ] **Step 3：heartbeat 同事务更新 Worker 活性并记录实时显存**

后端任务 heartbeat 成功时同时更新 Worker 活性：

```python
await db.execute(
    update(Worker)
    .where(Worker.worker_id == request.worker_id)
    .values(last_seen_at=now)
)
```

这样 30 秒 stale 告警不再依赖一次性注册时间。`Worker.available_vram_mib` 继续表示调度容量，不能被“当前空闲显存”覆盖；实时空闲显存只进入脱敏结构化日志和 Worker `/health`，由现有健康采集告警。

- [ ] **Step 4：运行测试并提交**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_generation_queue_status.py tests/test_worker.py -q
git add backend/app/maintenance.py backend/app/api/worker.py backend/tests/test_generation_queue_status.py backend/tests/test_worker.py
git commit -m "feat(ops): report generation queue health"
```

## Task 8：扩展 batch 16/24/32 配置和可复现实验报告

**Files:**
- Modify: `gpu_worker/worker/config.py`
- Modify: `gpu_worker/worker/capabilities/lipsync/lstmsync_adapter.py`
- Modify: `gpu_worker/worker/probes/lstmsync_benchmark.py`
- Modify: `gpu_worker/tests/probes/test_lstmsync_benchmark.py`
- Modify: `gpu_worker/tests/test_runner.py`

- [ ] **Step 1：写 batch 32 和报告字段失败测试**

```python
def test_config_accepts_batch_32(monkeypatch, valid_env):
    monkeypatch.setenv("LSTMSYNC_BATCH_SIZE", "32")
    assert WorkerConfig.from_env().lstmsync_batch_size == 32


def test_benchmark_report_records_batch_size(tmp_path, benchmark_config):
    config = replace(benchmark_config, output_dir=tmp_path, batch_size=24)
    _, report = run_benchmarks(config, runner_factory=fake_runner_factory)[0]
    assert report["batch_size"] == 24
```

- [ ] **Step 2：运行定点测试确认失败**

Run:

```powershell
Set-Location gpu_worker
python -m pytest tests/test_runner.py tests/probes/test_lstmsync_benchmark.py -q
```

Expected: 现有上限 16 且 benchmark 不记录 batch。

- [ ] **Step 3：最小扩展 batch 参数**

- `WorkerConfig` 允许 `1..32`，仍只有一个 resident LstmSync runner。
- `BenchmarkConfig` 增加 `batch_size: int = 16`。
- CLI 增加 `--batch-size`，choices 为 `16 24 32`。
- `_create_runner()` 把 batch 传给现有 adapter；报告顶层写 `batch_size`。
- 不改变 Qwen3-4B、CosyVoice、Whisper、分辨率、25fps、`libx264` 或媒体校验。

- [ ] **Step 4：报告峰值与最小剩余显存**

资源采样同时记录：

```python
"peak_gpu_memory_mib": peak_used,
"minimum_free_gpu_memory_mib": minimum_free,
"gpu_utilization_percent_p50": median(utilization_samples),
```

任何采样缺失使硬件 A/B 报告不合格，而不是用 0 代替。

- [ ] **Step 5：运行测试并提交**

```powershell
python -m pytest tests/test_runner.py tests/probes/test_lstmsync_benchmark.py tests/lipsync -q
git add gpu_worker/worker/config.py gpu_worker/worker/capabilities/lipsync/lstmsync_adapter.py gpu_worker/worker/probes/lstmsync_benchmark.py gpu_worker/tests/probes/test_lstmsync_benchmark.py gpu_worker/tests/test_runner.py
git commit -m "perf(worker): make lstmsync batch benchmarkable to 32"
```

## Task 9：统一集成、本地全矩阵和独立审查

**Files:**
- Modify only on conflict: files listed in Tasks 2–8
- Read: `docs/acceptance/memory.md`
- Read: `docs/acceptance/memory.yaml`

- [ ] **Step 1：后端、Worker、Flutter 候选各自产生独立提交**

每个代码 Agent 报告提交 SHA、`git status --short`、`git diff b8617ddff7614f1b860062854bfc81a9c78d3ff2...HEAD --stat` 和定点测试输出。主代理不得接受未提交文件或只有口头“通过”的结果。

- [ ] **Step 2：按依赖顺序 cherry-pick 到 integration 分支**

顺序固定为：Task 2 合同 → Task 3 队列 → Task 4 恢复 → Task 5 Worker → Task 7 监控 → Task 8 batch → Task 6 Flutter。冲突只在 integration worktree 解决；不得修改作者 worktree 或脏主工作树。

- [ ] **Step 3：运行后端完整矩阵**

Run:

```powershell
Set-Location D:\AI-Agent-Workspaces\kouboo\worktrees\commercial-generation-queue-integration\backend
python -m pytest -q
python -m mypy app
python -m alembic heads
```

Expected: 全部 pytest PASS、mypy 无错误、唯一 head 为 `n1o2p3q4r567`。

- [ ] **Step 4：运行 Worker 完整自动化矩阵**

Run:

```powershell
Set-Location ..\gpu_worker
python -m pytest -q -m 'not real_model'
```

Expected: 非真实模型测试全部 PASS；不能把缺 GPU 的 skip 报告成真实模型通过。

- [ ] **Step 5：运行 Flutter 完整矩阵**

Run:

```powershell
Set-Location ..\mobile
flutter pub get
dart format --output=none --set-exit-if-changed lib test
flutter analyze
flutter test
```

Expected: 格式、静态检查和全部测试 PASS。

- [ ] **Step 6：检查差异卫生和秘密**

Run:

```powershell
Set-Location ..
git diff --check b8617ddff7614f1b860062854bfc81a9c78d3ff2...HEAD
git status --short
git diff --name-status b8617ddff7614f1b860062854bfc81a9c78d3ff2...HEAD
rg -n --hidden -g '!**/.git/**' 'AKIA|LTAI|access[_-]?key|secret[_-]?key|Bearer [A-Za-z0-9._-]+' backend gpu_worker mobile
```

Expected: `diff --check` 无输出、worktree 干净、无新凭证或 Token。命中配置字段名可以人工核对，任何真实值必须移除并轮换。

- [ ] **Step 7：独立双阶段审查**

使用 `superpowers:requesting-code-review`：第一阶段审查规格覆盖和 API/迁移正确性；第二阶段审查并发、租约、安全、媒体质量回归和过度设计。审查者不得是任一代码提交作者。

- [ ] **Step 8：修复审查问题后重新跑受影响矩阵并形成候选提交**

只修复与本规格有关的问题。提交示例：

```powershell
git add backend/app backend/tests backend/migrations gpu_worker/worker gpu_worker/tests mobile/lib mobile/test
git commit -m "fix: address commercial queue review"
```

随后再次运行 Step 3–6。进入服务器前，用中文向用户报告所有候选提交、完整测试证据、`git status` 和 `git diff --stat`；未经批准不得合并主分支。

## Task 10：ECS green 与独立 PostgreSQL 迁移硬闸门

**Files:**
- Reuse: `scripts/deploy-ecs-acceptance.ps1`
- Reuse: `scripts/verify-ecs-acceptance.sh`
- Create at runtime: release archive and checksum outside Git worktree

- [ ] **Step 1：只读预检 ECS 和生产备份状态**

Run:

```powershell
ssh aliyun 'uname -a; df -h; docker version; docker compose version; date -Is'
ssh aliyun 'cd /opt/kouboo 2>/dev/null && git rev-parse HEAD || true; docker ps --format "{{.Names}} {{.Image}} {{.Status}}"'
```

Expected: 记录当前正式 commit、容器、数据盘、green 端口和恢复命令；不修改服务器。

- [ ] **Step 2：到达数据库/部署硬闸门后取得明确批准**

批准必须明确包含：release commit、archive SHA-256、green 端口、独立 acceptance 数据库、迁移 revision `n1o2p3q4r567` 和失败时停止 green 的命令。未批准则停在这里。

- [ ] **Step 3：构建可复现 release archive**

Run:

```powershell
New-Item -ItemType Directory -Force D:\AI-Agent-Workspaces\kouboo\artifacts | Out-Null
git archive --format=tar.gz --output D:\AI-Agent-Workspaces\kouboo\artifacts\kouboo-commercial-queue.tar.gz HEAD
Get-FileHash -Algorithm SHA256 D:\AI-Agent-Workspaces\kouboo\artifacts\kouboo-commercial-queue.tar.gz
git rev-parse HEAD
```

Expected: archive commit 与报告一致，哈希已记录。

- [ ] **Step 4：仅部署 ECS green，不切正式 Caddy/API**

复用 `scripts/deploy-ecs-acceptance.ps1`，使用隔离端口、隔离 Redis namespace、隔离 MinIO/OSS 前缀和独立 PostgreSQL acceptance 数据库。不得连接正式数据库执行迁移。

- [ ] **Step 5：在独立数据库验证 upgrade/downgrade/upgrade**

Run on green container:

```bash
python -m alembic upgrade n1o2p3q4r567
python -m alembic current
python -m alembic downgrade m0n1o2p3q456
python -m alembic upgrade n1o2p3q4r567
python -m alembic current
```

Expected: 两次 current 都是预期 revision；历史任务的 `original_queued_at = created_at`，索引存在且谓词使用大写枚举名称。

- [ ] **Step 6：运行 green API 和真实 PostgreSQL 并发验收**

验证健康、认证、10 用户并发、同用户 3→2、全局 21→20、幂等、FIFO、取消释放、一次重试、旧租约拒绝和 `generation-queue-status`。Expected: 所有断言 PASS，无生产数据变更。

- [ ] **Step 7：失败即停止 green，成功保留隔离候选供 RTX 验收**

失败时只停止本次 green 容器和隧道；正式 Caddy/API 不变。不得自动修改生产数据库或切正式入口。

## Task 11：RTX 隔离 batch A/B、真实队列、故障注入和 SLA

**Files:**
- Read: release archive from Task 10
- Runtime output: batch reports、媒体探测 JSON、任务日志和资源曲线

- [ ] **Step 1：只读记录正式 RTX Worker 和回滚事实**

Run:

```powershell
ssh -p 25428 root@connect.westd.seetacloud.com 'date -Is; nvidia-smi; ps -eo pid,lstart,cwd,args | grep "[p]ython.*worker"; df -h / /root /tmp'
```

Expected: 记录唯一正式 PID、commit、cwd、Python、env、runtime、health 端口和精确恢复命令；不停止进程、不上传候选。

- [ ] **Step 2：到达 RTX 部署硬闸门后取得明确批准**

批准必须包含当前正式事实、候选 commit/archive hash、独立 runtime/health 端口、acceptance ECS 隧道、只用 TERM 的停止/恢复策略。禁止 KILL、`pkill`、`killall`。

- [ ] **Step 3：上传并校验 archive，建立仅连接 acceptance 的隧道**

候选 env 不复用正式 runtime 目录；OSS 使用 acceptance 前缀。先验证 archive SHA-256，再启动候选健康检查。任何健康、注册或领取失败，TERM 停候选并按预检命令恢复正式 Worker。

- [ ] **Step 4：batch 16/24/32 同输入各运行三轮**

固定同一数字人、同一音色、同一约 2 分钟文案、同一字幕和“数字人→全屏视频原声→数字人”素材。每个 batch 预热后运行三轮，记录：总耗时、LstmSync 耗时、峰值/最小空闲显存、GPU 利用率、临时盘、完整媒体探测。

淘汰条件：任意 OOM/CUDA 错误、最小空闲显存 `< 2048 MiB`、任务未完成、OSS 缺对象、1080×1920/25fps/目标帧数/完整解码/A/V≤120ms/TTS/字幕/全屏素材任一失败。选择所有合格 batch 中热态中位数最快者。

- [ ] **Step 5：对最快 batch 做五轮热态 SLA**

计算：

```text
factor = (completed_at - started_at) / ffprobe_output_duration_seconds
P50 = 五个 factor 排序后的第 3 个
P95 = nearest-rank：第 ceil(0.95 * 5) 个，即最大值
```

Expected: P50 ≤ 2.5 且 P95 ≤ 3.0。

- [ ] **Step 6：若已达 SLA，停止增加复杂度**

这是强制 Ponytail/YAGNI 闸门：batch 已达 SLA 时，不实现数字人缓存、额外转码重构或流水线重叠，直接进入 Step 9。

- [ ] **Step 7：仅当 batch 未达 SLA，按计时证据开发一个新候选**

先比较 `generation_timing`。若重复数字人标准化是最大可消除项：在数字人 `avatar_prepare` 时上传内容哈希版本的标准化视频，把安全对象键写入现有 `Asset.validation_result["generation_cache"]`；generation payload 只传当前资产验证通过的 cache key，Worker 通过当前租约下载。源资产替换生成新哈希，失败不覆盖旧 ready cache。

若计时证明同一中间视频被重复解码/转码：只删除该一次重复工作并让同一 `Path` 流入下一阶段；保持最终 `libx264`、25fps 和所有媒体校验。为所改共享函数先写回归测试，再实施、完整重跑 Task 9–11。

- [ ] **Step 8：前三项仍不达 SLA 时，只评估同一任务内的有限重叠**

用阶段计时证明 LstmSync GPU 推理和上一段 CPU `libx264` 编码存在可重叠区间后，才创建独立候选：队列大小固定为 1，只允许“下一段单一 LstmSync runner 推理”与“上一段 CPU 编码”重叠；不得启动第二个完整任务、第二个 LstmSync runner、第二套 TTS/Whisper 模型或无界线程池。先写测试断言最大一个 GPU 推理和最大一个编码 future，再用相同 5 轮输入验证显存、稳定性和全部媒体门；无明确收益或任一退化立即删除该候选并保留上一版本。

- [ ] **Step 9：十个短任务验证真实 FIFO 和无泄漏**

10 个独立账号同时提交，记录 `(original_queued_at,id)`、claim、started、completed 顺序。单 RTX 应严格按键 claim；每个任务独立 workspace 和 `outputs/task_{task_id}/`。比较首尾 GPU/内存/临时盘，不能持续增长或跨任务出现脚本、音色、数字人、素材和 OSS 对象污染。

- [ ] **Step 10：执行故障注入**

- 处理时 TERM Worker：租约过期后同一任务自动重试 1/1，保持原 FIFO 键；恢复候选后完成。
- OSS 临时 5xx/超时：自动重试一次。
- 第二次基础设施失败：终态 FAILED，不永久 PROCESSING。
- TTS 内容不符或媒体质量失败：直接 FAILED，不自动重试。
- 旧 lease heartbeat/complete/fail：全部拒绝。

- [ ] **Step 11：无论成功失败都恢复正式 Worker，除非另有生产切换批准**

本任务只做隔离验收。TERM 停候选、关闭 acceptance 隧道并使用预检记录的原 env/Python/runtime 恢复正式 Worker。不得因为验收通过自动切生产。

## Task 12：Android 真机 E2E、压力验收和生产候选报告

**Files:**
- Build output: `mobile/build/app/outputs/flutter-apk/app-release.apk`
- Runtime evidence: APK SHA-256、adb 截图/日志、相册文件、OSS/任务探测报告

- [ ] **Step 1：在统一候选 commit 构建正式 APK**

Run:

```powershell
Set-Location D:\AI-Agent-Workspaces\kouboo\worktrees\commercial-generation-queue-integration\mobile
flutter clean
flutter pub get
flutter analyze
flutter test
flutter build apk --release
Get-FileHash -Algorithm SHA256 build\app\outputs\flutter-apk\app-release.apk
```

Expected: 构建成功，application ID 和既有正式 release keystore 不变；不得输出 keystore 密码。

- [ ] **Step 2：只读确认已连接和授权的真机**

Run:

```powershell
adb devices -l
adb shell getprop ro.product.model
adb shell dumpsys package cn.huameiwenhua.kouboo | Select-String version
```

Expected: 恰好一个已授权目标设备。安装 APK 属于真机状态变更，到达闸门后按批准执行；不清除用户数据。

- [ ] **Step 3：安装统一 APK，不清数据**

Run:

```powershell
adb install -r build\app\outputs\flutter-apk\app-release.apk
```

Expected: `Success`，已有账号、草稿和资源仍存在。

- [ ] **Step 4：执行完整真机流程**

依次验证：登录 → 抖音导入识别 → AI 改写 → 选择首帧数字人 → 试听/录制音色 → 字幕 → 按句插入全屏图片/视频 → 提交生成 → 查看真实排队位置 → 前后台切换 → 自动重试提示 → 完成后项目立即置顶 → 打开历史和新成品 → 播放 → 单独点击保存 → 系统相册可见。

一个操作只对应一个功能：播放不得自动保存，保存不得依赖播放。

- [ ] **Step 5：压力和媒体硬闸门**

通过 API 让 10 个账号同时提交、全局达到 20、同账号尝试第 3 个；手机验证中文限流错误且草稿保留。最终抽检所有真实成品：COMPLETED、OSS 主对象/preview、1080×1920、25fps、目标帧数、完整解码、A/V≤120ms、TTS 文案一致、口型一致、字幕单行无标点不越界、全屏视频原声存在且素材区无数字人口播字幕。

- [ ] **Step 6：形成生产候选报告，不自动切换**

报告必须列出：

- 统一候选 commit 和全部组成提交；
- 迁移 revision 与 upgrade/downgrade 证据；
- release archive/APK SHA-256；
- batch 选择、三轮 A/B、五轮 P50/P95；
- 10 用户/20 全局/2 单用户/FIFO/重试/故障注入结果；
- OSS 和全部媒体硬闸门；
- ECS、RTX、Android 精确回滚命令；
- `git status --short`、`git diff --stat` 和独立审查结论。

生产数据库迁移、Caddy/API 正式入口、RTX 正式 Worker 和 Android 正式发布必须作为最后一个独立硬闸门取得明确批准。批准前不得 merge `main/master`、push 或生产切换。

## 完成定义

只有以下条件同时满足才能报告“商业上线候选完成”：

- 真实 PostgreSQL 的 10 用户、20 全局、2 单用户、幂等、FIFO、取消、一次重试和旧租约测试全部通过；
- Worker/Backend/Flutter 完整自动化矩阵和独立审查通过；
- 最快合格 batch 无 OOM、最小空闲显存 ≥ 2 GiB，五轮热态 P50 ≤ 2.5、P95 ≤ 3.0；
- 10 个连续短任务无显存、内存、临时盘或跨任务数据泄漏；
- ECS green、迁移往返、RTX 隔离、故障注入、Android 真机播放/保存和全部媒体硬闸门通过；
- 统一 commit、archive/APK 哈希、备份、回滚命令和未解决阻塞均已书面记录；
- 未执行未经批准的生产数据库、Caddy、RTX 正式切换或主分支合并。
