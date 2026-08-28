# B3 Worker Lease and Cancellation Closure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the real GPU Worker self-register, propagate lease tokens, stop cooperatively on cancellation, and guarantee Task/Worker counter convergence after cancellation or Worker failure.

**Architecture:** Keep the existing FastAPI/SQLAlchemy Task and Worker tables. Use conditional database updates for lease transitions, Task → Worker ordering for multi-row transactions, and a stable `409 TASK_CANCELLED` protocol; the Worker uses a standard-library cancellation event checked between LstmSync segments. No new service, table, queue, or dependency is introduced.

**Tech Stack:** Python 3.11/3.12, FastAPI, SQLAlchemy 2 async, SQLite test database, PostgreSQL production database, httpx, asyncio, pytest.

**Base commit:** `f3140a08aa16ca8b1dfdf318b4b0f8821ed3b388`

**Design spec:** `docs/superpowers/specs/2026-08-05-b3-worker-lease-cancellation-design.md`

---

## File map and conflict boundaries

| Responsibility | Files |
|---|---|
| Backend lease terminal transitions and cancellation acknowledgement | `backend/app/api/worker.py`, `backend/tests/test_worker.py` |
| Expired cancelled-lease recovery before scheduling | `backend/app/services/task_dispatcher.py`, `backend/tests/test_scheduler.py` |
| Actual Worker registration and HTTP lease contract | `gpu_worker/main.py`, `gpu_worker/tests/test_worker_protocol.py` |
| Segment-boundary cancellation | `gpu_worker/worker/capabilities/lipsync/pipeline.py`, `gpu_worker/tests/lipsync/test_pipeline.py` |
| Operator configuration | `QUICKSTART.md`, `DEPLOYMENT.md` |

Tasks 1 and 2 both modify the Task/Worker transaction contract and must run serially. Task 3 depends on Task 1's `TASK_CANCELLED` response. Task 4 can only start after Task 3 fixes the Worker cancellation event. Task 5 follows the final Worker configuration names. Do not parallelize implementation tasks.

---

### Task 1: Atomically acknowledge PROCESSING cancellation

**Files:**
- Modify: `backend/app/api/worker.py`
- Test: `backend/tests/test_worker.py`
- Test: `backend/tests/test_scheduler.py`

- [ ] **Step 1: Add failing cancellation acknowledgement tests**

Add this fixture-local helper in `backend/tests/test_worker.py`; the assertions still exercise public HTTP routes, not private production helpers:

```python
async def create_claimed_task(
    client,
    worker_headers,
    test_user,
    db_session,
    *,
    worker_id: str,
):
    worker = Worker(
        worker_id=worker_id,
        capabilities_json='["video_generation"]',
        model_versions_json="{}",
        available_vram_mib=8192,
        max_concurrency=1,
        active_tasks=0,
        enabled=True,
        last_seen_at=datetime.now(timezone.utc),
    )
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"prompt":"test"}',
        required_capability="video_generation",
    )
    db_session.add_all([worker, task])
    await db_session.commit()
    response = await client.post(
        "/worker/claim",
        json={"worker_id": worker_id, "lease_duration_seconds": 300},
        headers=worker_headers,
    )
    assert response.status_code == 200
    return worker, task, response.json()["lease_token"]
```

```python
@pytest.mark.asyncio
async def test_cancelled_processing_heartbeat_settles_task_and_worker(
    client, worker_headers, test_user, db_session
):
    worker, task, lease_token = await create_claimed_task(
        client, worker_headers, test_user, db_session,
        worker_id="cancel-heartbeat-worker",
    )
    task.cancel_requested = True
    await db_session.commit()

    response = await client.post(
        f"/worker/tasks/{task.id}/heartbeat",
        json={
            "worker_id": worker.worker_id,
            "lease_token": lease_token,
            "progress": 25,
            "lease_duration_seconds": 300,
        },
        headers=worker_headers,
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "TASK_CANCELLED"
    await db_session.refresh(task)
    await db_session.refresh(worker)
    assert task.status == TaskStatus.CANCELLED
    assert task.lease_token is None
    assert task.lease_expires_at is None
    assert task.completed_at is not None
    assert worker.active_tasks == 0
```

Add a true cancel/terminal race test. Either terminal result is allowed when requests overlap, but lease and counter invariants are not negotiable:

```python
@pytest.mark.parametrize(
    "endpoint,payload,terminal_status",
    [
        ("complete", {"output_data": {"result": "ok"}}, TaskStatus.COMPLETED),
        ("fail", {"error_message": "injected"}, TaskStatus.FAILED),
    ],
)
async def test_cancel_terminal_race_releases_worker_once(
    endpoint, payload, terminal_status,
    client, worker_headers, auth_headers, test_user, db_session,
):
    worker, task, lease_token = await create_claimed_task(
        client, worker_headers, test_user, db_session,
        worker_id=f"race-cancel-{endpoint}",
    )
    cancel_response, terminal_response = await asyncio.gather(
        client.post(f"/tasks/{task.id}/cancel", headers=auth_headers(test_user.id)),
        client.post(
            f"/worker/tasks/{task.id}/{endpoint}",
            json={
                "worker_id": worker.worker_id,
                "lease_token": lease_token,
                **payload,
            },
            headers=worker_headers,
        ),
    )

    assert cancel_response.status_code in (204, 400)
    assert terminal_response.status_code in (204, 409)
    await db_session.refresh(task)
    await db_session.refresh(worker)
    assert task.status in (TaskStatus.CANCELLED, terminal_status)
    assert task.lease_token is None
    assert task.lease_expires_at is None
    assert worker.active_tasks == 0
```

Add a parameterized test proving complete and fail cannot override an already committed cancel request:

```python
@pytest.mark.parametrize(
    "endpoint,payload",
    [
        ("complete", {"output_data": {"video_url": "https://example.invalid/out.mp4"}}),
        ("fail", {"error_message": "late worker failure"}),
    ],
)
async def test_cancel_request_wins_over_late_terminal_report(
    endpoint, payload, client, worker_headers, test_user, db_session
):
    worker, task, lease_token = await create_claimed_task(
        client, worker_headers, test_user, db_session,
        worker_id=f"cancel-{endpoint}-worker",
    )
    task.cancel_requested = True
    await db_session.commit()

    response = await client.post(
        f"/worker/tasks/{task.id}/{endpoint}",
        json={"worker_id": worker.worker_id, "lease_token": lease_token, **payload},
        headers=worker_headers,
    )

    assert response.status_code == 409
    await db_session.refresh(task)
    await db_session.refresh(worker)
    assert task.status == TaskStatus.CANCELLED
    assert task.output_data is None
    assert task.error_message is None
    assert worker.active_tasks == 0
```

- [ ] **Step 2: Run the new tests and verify RED**

Run:

```powershell
python -m pytest backend/tests/test_worker.py -q -ra -k "cancelled_processing or cancel_request_wins"
```

Expected: FAIL because heartbeat currently returns 204 and complete/fail currently write COMPLETED/FAILED.

- [ ] **Step 3: Implement one CAS cancellation settlement path**

In `backend/app/api/worker.py`, import `update` and add these private helpers near the router definition:

```python
CANCELLED_DETAIL = {
    "code": "TASK_CANCELLED",
    "message": "任务已取消，Worker 必须停止当前执行",
}


async def _release_worker_slot(db: AsyncSession, worker_id: str) -> None:
    await db.execute(
        update(Worker)
        .where(Worker.worker_id == worker_id, Worker.active_tasks > 0)
        .values(active_tasks=Worker.active_tasks - 1)
    )


async def _settle_requested_cancellation(
    db: AsyncSession,
    *,
    task_id: int,
    worker_id: str,
    lease_token: str,
) -> bool:
    result = await db.execute(
        update(Task)
        .where(
            Task.id == task_id,
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == worker_id,
            Task.lease_token == lease_token,
            Task.cancel_requested.is_(True),
        )
        .values(
            status=TaskStatus.CANCELLED,
            completed_at=datetime.now(timezone.utc),
            lease_token=None,
            lease_expires_at=None,
        )
    )
    if result.rowcount != 1:
        return False
    await _release_worker_slot(db, worker_id)
    await db.commit()
    return True
```

For heartbeat, complete and fail, make the normal update conditional on `cancel_requested.is_(False)`. If it changes zero rows, call `_settle_requested_cancellation`. When settlement returns true, raise:

```python
raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CANCELLED_DETAIL)
```

Use these exact normal CAS conditions and values:

```python
common_conditions = (
    Task.id == task_id,
    Task.status == TaskStatus.PROCESSING,
    Task.worker_id == request.worker_id,
    Task.lease_token == request.lease_token,
    Task.cancel_requested.is_(False),
)

heartbeat_update = (
    update(Task)
    .where(*common_conditions)
    .values(
        progress=request.progress,
        lease_expires_at=datetime.now(timezone.utc)
        + timedelta(seconds=request.lease_duration_seconds),
    )
)
complete_update = (
    update(Task)
    .where(*common_conditions)
    .values(
        status=TaskStatus.COMPLETED,
        progress=100,
        output_data=json.dumps(request.output_data),
        completed_at=datetime.now(timezone.utc),
        lease_token=None,
        lease_expires_at=None,
    )
)
fail_update = (
    update(Task)
    .where(*common_conditions)
    .values(
        status=TaskStatus.FAILED,
        error_message=request.error_message,
        completed_at=datetime.now(timezone.utc),
        lease_token=None,
        lease_expires_at=None,
        retry_count=Task.retry_count + 1,
    )
)
```

Complete and fail call `_release_worker_slot` only after their own Task CAS changes exactly one row. Heartbeat commits without decrement after one changed row. On a zero-row result that is not cancellation, roll back and query the current Task with `populate_existing=True`; return 404 if absent, 400 if not PROCESSING, then 403 for Worker mismatch or lease mismatch. This preserves the current public error contract without writing stale ORM state.

- [ ] **Step 4: Run cancellation and terminal regression tests**

Run:

```powershell
python -m pytest backend/tests/test_worker.py backend/tests/test_scheduler.py -q -ra
```

Expected: all tests pass; no B6 tests are involved.

- [ ] **Step 5: Repeat terminal races**

Run five times:

```powershell
python -m pytest backend/tests/test_scheduler.py::TestConcurrentDatabaseRaces -q -ra
```

Expected each round: 6 passed, with no counter leak or stale heartbeat overwrite.

- [ ] **Step 6: Commit Task 1**

```powershell
git add backend/app/api/worker.py backend/tests/test_worker.py backend/tests/test_scheduler.py
git commit -m "fix: settle cooperative task cancellation"
```

---

### Task 2: Recover expired cancelled leases before claim

**Files:**
- Modify: `backend/app/services/task_dispatcher.py`
- Test: `backend/tests/test_scheduler.py`

- [ ] **Step 1: Add a failing Worker-crash recovery test**

Add a test that creates an expired PROCESSING task owned by an old Worker with `cancel_requested=True` and `active_tasks=1`, plus a compatible PENDING task and a new Worker:

```python
async def test_claim_settles_expired_cancel_before_assigning_next_task(
    self, db: AsyncSession, test_user_b3: User
):
    old_worker = Worker(
        worker_id="crashed-worker",
        capabilities_json='["video_generation"]',
        model_versions_json="{}",
        available_vram_mib=8192,
        max_concurrency=1,
        active_tasks=1,
        enabled=True,
        last_seen_at=datetime.now(timezone.utc),
    )
    new_worker = Worker(
        worker_id="replacement-worker",
        capabilities_json='["video_generation"]',
        model_versions_json="{}",
        available_vram_mib=8192,
        max_concurrency=1,
        active_tasks=0,
        enabled=True,
        last_seen_at=datetime.now(timezone.utc),
    )
    cancelled = Task(
        owner_user_id=test_user_b3.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PROCESSING,
        input_data='{"prompt":"cancelled"}',
        required_capability="video_generation",
        worker_id=old_worker.worker_id,
        lease_token="expired-cancel-token",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        cancel_requested=True,
    )
    pending = Task(
        owner_user_id=test_user_b3.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"prompt":"next"}',
        required_capability="video_generation",
    )
    db.add_all([old_worker, new_worker, cancelled, pending])
    await db.commit()

    from app.services.task_dispatcher import find_and_claim_task
    claimed, _token = await find_and_claim_task(db, new_worker.worker_id, 300)

    await db.refresh(cancelled)
    await db.refresh(old_worker)
    assert cancelled.status == TaskStatus.CANCELLED
    assert cancelled.lease_token is None
    assert old_worker.active_tasks == 0
    assert claimed.id == pending.id
```

The cancelled task's required capability must not match the replacement Worker in one variant, proving cleanup is independent of scheduling compatibility.

- [ ] **Step 2: Run the recovery test and verify RED**

Run:

```powershell
python -m pytest backend/tests/test_scheduler.py -q -ra -k "settles_expired_cancel"
```

Expected: FAIL because the dispatcher excludes every `cancel_requested` task and never releases the old Worker slot.

- [ ] **Step 3: Implement expired cancellation cleanup**

In `backend/app/services/task_dispatcher.py`, add a private function that locks the Task before touching its Worker and uses Task CAS as the single-winner guard:

```python
async def _settle_one_expired_cancellation(
    db: AsyncSession, now: datetime
) -> bool:
    result = await db.execute(
        select(Task)
        .where(
            Task.status == TaskStatus.PROCESSING,
            Task.cancel_requested.is_(True),
            Task.lease_expires_at < now,
        )
        .order_by(Task.lease_expires_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    task = result.scalar_one_or_none()
    if task is None:
        return False

    settled = await db.execute(
        update(Task)
        .where(
            Task.id == task.id,
            Task.status == TaskStatus.PROCESSING,
            Task.cancel_requested.is_(True),
            Task.worker_id == task.worker_id,
            Task.lease_token == task.lease_token,
            Task.lease_expires_at == task.lease_expires_at,
        )
        .values(
            status=TaskStatus.CANCELLED,
            completed_at=now,
            lease_token=None,
            lease_expires_at=None,
        )
    )
    if settled.rowcount == 1 and task.worker_id:
        await db.execute(
            update(Worker)
            .where(Worker.worker_id == task.worker_id, Worker.active_tasks > 0)
            .values(active_tasks=Worker.active_tasks - 1)
        )
    await db.commit()
    return True
```

At the start of `find_and_claim_task`, repeatedly call the helper until it returns false, then calculate a fresh `now` and enter the existing claim path:

```python
while await _settle_one_expired_cancellation(db, datetime.now(timezone.utc)):
    pass
now = datetime.now(timezone.utc)
```

Do not apply capability or VRAM filters to cancellation cleanup. Do not recurse into `find_and_claim_task`.

- [ ] **Step 4: Run scheduler, Worker and migration regression tests**

```powershell
python -m pytest backend/tests/test_scheduler.py backend/tests/test_worker.py backend/tests/test_tasks.py -q -ra
python -m pytest backend/tests/test_migrations.py -q -ra
```

Expected: all pass.

- [ ] **Step 5: Commit Task 2**

```powershell
git add backend/app/services/task_dispatcher.py backend/tests/test_scheduler.py
git commit -m "fix: expire cancelled worker leases"
```

---

### Task 3: Register the real GPU Worker and propagate lease tokens

**Files:**
- Modify: `gpu_worker/main.py`
- Create: `gpu_worker/tests/test_worker_protocol.py`

- [ ] **Step 1: Write failing HTTP contract tests with `httpx.MockTransport`**

Create `gpu_worker/tests/test_worker_protocol.py`. Use this factory so every client is closed and every request is captured:

```python
from types import SimpleNamespace

import httpx
import pytest

from main import GPUWorker, execute_segmented_lipsync


async def make_worker(tmp_path, *, heartbeat_cancelled: bool = False):
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/worker/claim":
            return httpx.Response(
                200,
                json={
                    "task_id": 42,
                    "task_type": "video_generation",
                    "input_data": {},
                    "lease_token": "lease-42",
                    "lease_expires_at": "2026-08-05T12:00:00Z",
                },
            )
        if request.url.path.endswith("/heartbeat") and heartbeat_cancelled:
            return httpx.Response(
                409,
                json={
                    "detail": {
                        "code": "TASK_CANCELLED",
                        "message": "cancelled",
                    }
                },
            )
        return httpx.Response(204 if "/tasks/" in request.url.path else 200, json={})

    config = SimpleNamespace(
        worker_id="gpu-test-1",
        api_base_url="http://test",
        worker_token="worker-token",
        poll_interval=0,
        heartbeat_interval=0,
        lease_duration=300,
        capabilities=["video_generation"],
        model_versions={"lstmsync": "256.m.onnx"},
        available_vram_mib=32768,
        max_concurrency=1,
        lstmsync_weights=tmp_path / "256.m.onnx",
        hubert_model=tmp_path / "hubert",
        checkpoints=tmp_path / "checkpoints",
        workspace=tmp_path / "workspace",
    )
    worker = GPUWorker(config)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    return worker, requests
```

```python
@pytest.mark.asyncio
async def test_register_happens_before_first_claim(tmp_path):
    worker, recorded_requests = await make_worker(tmp_path)
    try:
        await worker._register_worker()
        await worker._claim_task()
    finally:
        await worker.client.aclose()

    assert [request.url.path for request in recorded_requests] == [
        "/worker/register",
        "/worker/claim",
    ]
    payload = json.loads(recorded_requests[0].content)
    assert payload == {
        "worker_id": "gpu-test-1",
        "capabilities": ["video_generation"],
        "model_versions": {"lstmsync": "256.m.onnx"},
        "available_vram_mib": 32768,
        "max_concurrency": 1,
    }
```

Add a test for all lease-bound requests:

```python
@pytest.mark.asyncio
async def test_lease_token_is_sent_to_heartbeat_complete_and_fail(tmp_path):
    worker, recorded_requests = await make_worker(tmp_path)
    worker.current_task_id = 42
    worker.current_lease_token = "lease-42"

    try:
        await worker._heartbeat_once(progress=30)
        await worker._complete_task(42, {"video_url": "https://example.invalid/out.mp4"})
        await worker._fail_task(42, "injected")
    finally:
        await worker.client.aclose()

    bodies = [json.loads(request.content) for request in recorded_requests]
    assert [body["lease_token"] for body in bodies] == ["lease-42"] * 3
```

Add a 409 response test:

```python
@pytest.mark.asyncio
async def test_task_cancelled_response_sets_local_event(tmp_path):
    worker, _requests = await make_worker(tmp_path, heartbeat_cancelled=True)
    worker.current_task_id = 42
    worker.current_lease_token = "lease-42"

    try:
        keep_running = await worker._heartbeat_once(progress=30)
    finally:
        await worker.client.aclose()

    assert keep_running is False
    assert worker.cancel_event.is_set()
```

Add a transient registration retry test without sleeping:

```python
@pytest.mark.asyncio
async def test_registration_retries_transport_failure(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    worker, _requests = await make_worker(tmp_path)
    worker._register_worker = AsyncMock(
        side_effect=[httpx.ConnectError("offline"), None]
    )
    sleep = AsyncMock()
    monkeypatch.setattr("main.asyncio.sleep", sleep)
    try:
        await worker._register_until_ready()
    finally:
        await worker.client.aclose()

    assert worker._register_worker.await_count == 2
    sleep.assert_awaited_once_with(worker.config.poll_interval)
```

- [ ] **Step 2: Run Worker protocol tests and verify RED**

```powershell
python -m pytest gpu_worker/tests/test_worker_protocol.py -q -ra
```

Expected: FAIL because registration, current lease storage, `_heartbeat_once`, and cancellation event do not exist.

- [ ] **Step 3: Add minimal Worker configuration and registration**

In `gpu_worker/main.py`, define a lazy runtime probe without adding a library:

```python
def detect_available_vram_mib(configured_mib: int) -> int:
    if configured_mib > 0:
        return configured_mib
    try:
        import torch

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA is not available")
        return torch.cuda.get_device_properties(0).total_memory // (1024 * 1024)
    except (ImportError, RuntimeError) as exc:
        raise ValueError(
            "AVAILABLE_VRAM_MIB must be positive when CUDA VRAM detection is unavailable"
        ) from exc
```

After `lstmsync_weights` and the other model paths have been assigned in `WorkerConfig.__init__`, add:

```python
self.capabilities = [
    item.strip()
    for item in os.getenv("WORKER_CAPABILITIES", "video_generation").split(",")
    if item.strip()
]
self.model_versions = json.loads(
    os.getenv(
        "WORKER_MODEL_VERSIONS",
        json.dumps({"lstmsync": self.lstmsync_weights.name}),
    )
)
self.available_vram_mib = detect_available_vram_mib(
    int(os.getenv("AVAILABLE_VRAM_MIB", "0"))
)
self.max_concurrency = int(os.getenv("MAX_CONCURRENCY", "1"))
```

Reject invalid local configuration before registration:

```python
if not self.capabilities:
    raise ValueError("WORKER_CAPABILITIES must contain at least one capability")
if not isinstance(self.model_versions, dict):
    raise ValueError("WORKER_MODEL_VERSIONS must be a JSON object")
if self.max_concurrency < 1:
    raise ValueError("MAX_CONCURRENCY must be at least 1")
```

Add `_register_worker`:

```python
async def _register_worker(self) -> None:
    response = await self.client.post(
        "/worker/register",
        json={
            "worker_id": self.config.worker_id,
            "capabilities": self.config.capabilities,
            "model_versions": self.config.model_versions,
            "available_vram_mib": self.config.available_vram_mib,
            "max_concurrency": self.config.max_concurrency,
        },
    )
    response.raise_for_status()
```

Add the bounded-error retry loop:

```python
async def _register_until_ready(self) -> None:
    while not self.shutdown:
        try:
            await self._register_worker()
            return
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code < 500:
                raise
            logger.error("Worker registration server error: %s", exc)
        except httpx.RequestError as exc:
            logger.error("Worker registration connection error: %s", exc)
        await asyncio.sleep(self.config.poll_interval)
    raise RuntimeError("Worker stopped before registration completed")
```

Call `_register_until_ready` after successful model loading and before entering the work loop. Thus 401/403/422 stop startup, while transport failures and server 5xx responses use the existing polling delay.

- [ ] **Step 4: Store and propagate the lease token**

Import `threading`, define `class TaskCancelled(RuntimeError): pass`, add `current_lease_token: str | None = None` and `cancel_event = threading.Event()` in `GPUWorker.__init__`, set the token from claim before starting heartbeat, and clear both task identifiers in `finally`. Clear the event when a new task is claimed.

Use one exact response predicate:

```python
def _is_task_cancelled(response: httpx.Response) -> bool:
    if response.status_code != 409:
        return False
    try:
        return response.json().get("detail", {}).get("code") == "TASK_CANCELLED"
    except (TypeError, ValueError):
        return False
```

Extract one heartbeat request:

```python
async def _heartbeat_once(self, progress: int) -> bool:
    response = await self.client.post(
        f"/worker/tasks/{self.current_task_id}/heartbeat",
        json={
            "worker_id": self.config.worker_id,
            "lease_token": self.current_lease_token,
            "progress": progress,
            "lease_duration_seconds": self.config.lease_duration,
        },
    )
    if _is_task_cancelled(response):
        self.cancel_event.set()
        return False
    response.raise_for_status()
    return True
```

The heartbeat loop calls `_heartbeat_once` immediately, breaks on false, then sleeps between successful heartbeats. Include `current_lease_token` in complete and fail JSON bodies. If complete or fail receives the same cancellation response, set the event and raise `TaskCancelled`; `_work_loop` catches it separately and sends no further terminal report.

Do not treat unrelated 409 responses or malformed bodies as cancellation.

- [ ] **Step 5: Run Worker protocol tests**

```powershell
python -m pytest gpu_worker/tests/test_worker_protocol.py -q -ra
```

Expected: all pass.

- [ ] **Step 6: Commit Task 3**

```powershell
git add gpu_worker/main.py gpu_worker/tests/test_worker_protocol.py
git commit -m "fix: honor worker registration and leases"
```

---

### Task 4: Stop LstmSync at segment boundaries without blocking heartbeat

**Files:**
- Modify: `gpu_worker/worker/capabilities/lipsync/pipeline.py`
- Modify: `gpu_worker/main.py`
- Test: `gpu_worker/tests/lipsync/test_pipeline.py`
- Test: `gpu_worker/tests/test_worker_protocol.py`

- [ ] **Step 1: Write a failing segment cancellation test**

Create a two-segment pipeline case. The first mocked LstmSync invocation sets cancellation; assert no second segment or concat command runs:

```python
def test_pipeline_cancellation_stops_before_next_segment(tmp_path, monkeypatch):
    from gpu_worker.worker.capabilities.lipsync.pipeline import (
        LipsyncCancelled,
        execute_segmented_lipsync,
    )

    cancelled = False
    lstmsync_calls = 0
    concat_calls = 0

    normalized_video = tmp_path / "normalized-video.mp4"
    normalized_audio = tmp_path / "normalized-audio.wav"
    weights = tmp_path / "256.m.onnx"
    hubert = tmp_path / "hubert"
    checkpoints = tmp_path / "checkpoints"
    for path in (normalized_video, normalized_audio, weights):
        path.write_bytes(b"input")
    hubert.mkdir()
    checkpoints.mkdir()

    def mock_run_lstmsync(request, *_args, **_kwargs):
        nonlocal cancelled, lstmsync_calls
        lstmsync_calls += 1
        request.output_path.write_bytes(b"segment")
        cancelled = True
        return {"status": "completed", "output_path": str(request.output_path)}

    def command(argv, **_kwargs):
        nonlocal concat_calls
        if "-f" in argv and "concat" in argv:
            concat_calls += 1
        Path(argv[-1]).write_bytes(b"media")

        class Completed:
            returncode = 0
            stdout = ""
            stderr = ""

        return Completed()

    def probe(path):
        path = Path(path)
        if path.suffix == ".wav":
            return {
                "streams": [
                    {"codec_type": "audio", "sample_rate": "16000", "channels": 1}
                ],
                "format": {"duration": "60.000"},
            }
        return {
            "streams": [
                {
                    "codec_type": "video",
                    "avg_frame_rate": "25/1",
                    "nb_frames": "1500",
                },
                {"codec_type": "audio"},
            ],
            "format": {"duration": "60.000"},
        }

    import gpu_worker.worker.capabilities.lipsync.pipeline as pipeline_module
    monkeypatch.setattr(pipeline_module, "run_lstmsync", mock_run_lstmsync)

    with pytest.raises(LipsyncCancelled):
        execute_segmented_lipsync(
            normalized_video=normalized_video,
            normalized_audio=normalized_audio,
            duration_ms=120_000,
            workspace=tmp_path / "segments",
            output_path=tmp_path / "joined.mp4",
            weights_path=weights,
            hubert_path=hubert,
            checkpoints_path=checkpoints,
            runner=object(),
            run=command,
            probe=probe,
            max_segment_ms=60_000,
            cancel_check=lambda: cancelled,
        )

    assert lstmsync_calls == 1
    assert concat_calls == 0
```

- [ ] **Step 2: Verify the pipeline test is RED**

```powershell
python -m pytest gpu_worker/tests/lipsync/test_pipeline.py -q -ra -k cancellation
```

Expected: FAIL because `cancel_check` and `LipsyncCancelled` are not defined.

- [ ] **Step 3: Add the cancellation boundary to the pipeline**

In `pipeline.py` define:

```python
class LipsyncCancelled(RuntimeError):
    pass
```

Add `cancel_check: Callable[[], bool] | None = None` to `execute_segmented_lipsync`, normalize it with `cancel_check = cancel_check or (lambda: False)`, and raise `LipsyncCancelled` before starting each segment, after each segment completes, and before final concat.

Do not attempt to kill a running model call or subprocess mid-segment.

- [ ] **Step 4: Run synchronous LstmSync work in a standard-library thread**

In `GPUWorker._execute_task`, replace the direct pipeline call with:

```python
result = await asyncio.to_thread(
    execute_segmented_lipsync,
    normalized_video=normalized_video,
    normalized_audio=normalized_audio,
    duration_ms=duration_ms,
    workspace=task_workspace / "segments",
    output_path=output_path,
    weights_path=self.config.lstmsync_weights,
    hubert_path=self.config.hubert_model,
    checkpoints_path=self.config.checkpoints,
    runner=self.lstmsync_runner,
    run=subprocess.run,
    max_segment_ms=60_000,
    cancel_check=self.cancel_event.is_set,
)
```

Catch `LipsyncCancelled` separately in `_work_loop`; clean the workspace, log cancellation, and send neither complete nor fail. If complete or fail receives `TASK_CANCELLED`, convert it to the same local cancellation path.

- [ ] **Step 5: Add and run a thread-offload contract test**

In `test_worker_protocol.py`, prove `_execute_task` awaits `asyncio.to_thread` with the cancellation callback instead of calling LstmSync directly:

```python
@pytest.mark.asyncio
async def test_execute_task_offloads_lipsync_and_passes_cancel_check(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    worker, _requests = await make_worker(tmp_path)
    audio = tmp_path / "audio.wav"
    video = tmp_path / "video.mp4"
    audio.write_bytes(b"audio")
    video.write_bytes(b"video")
    worker._prepare_audio = AsyncMock(return_value=audio)
    worker._prepare_video = AsyncMock(return_value=video)

    async def normalize(_video, _audio, output_video, output_audio):
        output_video.parent.mkdir(parents=True, exist_ok=True)
        output_video.write_bytes(b"video")
        output_audio.write_bytes(b"audio")

    worker._normalize_media = normalize
    worker._upload_to_oss = AsyncMock(return_value="https://example.invalid/out.mp4")
    monkeypatch.setattr(
        "main.probe_media",
        lambda *_args, **_kwargs: {"format": {"duration": 120.0}},
    )
    offload = AsyncMock(
        return_value={"segment_count": 2, "checks": {"performed": True}}
    )
    monkeypatch.setattr("main.asyncio.to_thread", offload)

    try:
        await worker._execute_task(
            {"task_id": 42, "task_type": "video_generation", "input_data": {}}
        )
    finally:
        await worker.client.aclose()

    offload.assert_awaited_once()
    _function, = offload.await_args.args
    assert _function is execute_segmented_lipsync
    assert offload.await_args.kwargs["cancel_check"]() is False
```

Because `_heartbeat_loop` is an asyncio task and the only long LstmSync call is now in `to_thread`, the event loop remains available for heartbeat requests while a segment runs.

```powershell
python -m pytest gpu_worker/tests/test_worker_protocol.py gpu_worker/tests/lipsync/test_pipeline.py -q -ra
```

Expected: all pass.

- [ ] **Step 6: Run all GPU Worker tests**

```powershell
python -m pytest gpu_worker/tests -q -ra
```

Expected: all runnable local tests pass; hardware-only tests must retain their existing explicit skip behavior rather than being silently removed.

- [ ] **Step 7: Commit Task 4**

```powershell
git add gpu_worker/main.py gpu_worker/worker/capabilities/lipsync/pipeline.py gpu_worker/tests/test_worker_protocol.py gpu_worker/tests/lipsync/test_pipeline.py
git commit -m "fix: stop cancelled lipsync jobs"
```

---

### Task 5: Correct operator token and Worker capacity configuration

**Files:**
- Modify: `QUICKSTART.md`
- Modify: `DEPLOYMENT.md`

- [ ] **Step 1: Add `GPU_WORKER_TOKEN` to both backend environment blocks**

In each backend `.env` heredoc, add an independently generated Worker credential next to `SECRET_KEY`:

```bash
SECRET_KEY=$(openssl rand -hex 32)
GPU_WORKER_TOKEN=$(openssl rand -hex 32)
```

Do not derive one value from the other.

- [ ] **Step 2: Document the exact Worker variables**

Use the matching backend token as `WORKER_TOKEN` and document the final configuration names:

```dotenv
WORKER_TOKEN=<与后端 GPU_WORKER_TOKEN 相同>
WORKER_CAPABILITIES=video_generation
WORKER_MODEL_VERSIONS={"lstmsync":"256.m.onnx"}
AVAILABLE_VRAM_MIB=32768
MAX_CONCURRENCY=1
```

Explain that `AVAILABLE_VRAM_MIB=0` requests runtime detection and that an explicit positive value is the hardware calibration override.

- [ ] **Step 3: Verify documentation contracts**

Run:

```powershell
$bad = rg -n -i "WORKER_TOKEN.*SECRET_KEY|SECRET_KEY.*WORKER_TOKEN" -g "*.md" -g "*.example" -g "*.yml" -g "*.yaml" .
if ($LASTEXITCODE -eq 0) { $bad; exit 1 }
rg -n "GPU_WORKER_TOKEN=" QUICKSTART.md DEPLOYMENT.md
rg -n "WORKER_CAPABILITIES|WORKER_MODEL_VERSIONS|AVAILABLE_VRAM_MIB|MAX_CONCURRENCY" QUICKSTART.md DEPLOYMENT.md
```

Expected: no JWT/Worker token confusion; both documents define the backend token and Worker capacity variables.

- [ ] **Step 4: Commit Task 5**

```powershell
git add QUICKSTART.md DEPLOYMENT.md
git commit -m "docs: configure worker registration credentials"
```

---

### Task 6: B3 verification and two-stage review

**Files:**
- No production changes unless a reviewer finds a verified defect.

- [ ] **Step 1: Run the complete B3 backend gate**

```powershell
python -m pytest backend/tests/test_config.py backend/tests/test_scheduler.py backend/tests/test_tasks.py backend/tests/test_worker.py -q -ra
python -m pytest backend/tests/security/test_fault_injection.py -q -ra -k "not storage_delete_retries_transient_failure and not login_rate_limit_returns_429"
python -m pytest backend/tests/test_projects.py backend/tests/security/test_tenant_isolation.py backend/tests/test_migrations.py -q -ra
```

Expected: all selected tests pass.

- [ ] **Step 2: Repeat all database races five times**

```powershell
for ($i=1; $i -le 5; $i++) {
    python -m pytest backend/tests/test_scheduler.py::TestConcurrentDatabaseRaces -q -ra
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
```

Expected: every round passes.

- [ ] **Step 3: Run GPU and repository checks**

```powershell
python -m pytest gpu_worker/tests -q -ra
python -m pytest backend/tests --collect-only -q
alembic -c backend/alembic.ini heads
git diff --check
git status --short
```

Expected: GPU tests pass, backend collection succeeds, Alembic reports only `g3h4i5j6k789 (head)`, diff check passes, and the implementation worktree is clean.

- [ ] **Step 4: Run the full backend suite and validate the exact planned RED set**

```powershell
python -m pytest backend/tests -q -ra
```

Until B6 is implemented, expected failures are exactly:

```text
test_storage_delete_retries_transient_failure
test_login_rate_limit_returns_429
test_successful_login_emits_complete_audit_event
test_login_audit_event_redacts_email_local_part
```

Any additional failure blocks B3.

- [ ] **Step 5: Independent specification review**

Give a fresh read-only reviewer the approved supplemental spec, the original design/implementation documents, the B3 commit range, and all verification evidence. Require an exact `B3 SPEC APPROVED` verdict or severity-ranked findings. Do not start quality review before approval.

- [ ] **Step 6: Independent code-quality review**

After specification approval, give a different fresh read-only reviewer the immutable candidate HEAD and base. Require checks for transaction races, counter double-release, lease-token handling, event-loop blocking, cancellation cleanup, secrets, scope, tests, and Ponytail/YAGNI compliance. Require an exact `B3 QUALITY APPROVED` verdict or severity-ranked findings.

- [ ] **Step 7: Freeze B3 candidate**

If either reviewer finds Critical or Important issues, return to the owning task, add a failing test, make the minimal fix, rerun verification, commit, and repeat both reviews on the new HEAD. Only after both explicit approvals may the controller mark B3 complete and begin B4.
