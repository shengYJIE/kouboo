"""Test B3 scheduler: capability-aware Worker registration and task claiming"""
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timedelta, timezone

from app.main import app
from app.models.task import Task, TaskStatus
from app.models.worker import Worker
from app.models.user import User
from app.services.password import hash_password
from app.services.token import create_access_token


pytestmark = pytest.mark.asyncio


@pytest.fixture
async def test_user_b3(db: AsyncSession) -> User:
    """Create test user for B3 tests"""
    user = User(email="b3test@example.com", hashed_password=hash_password("password123"))
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@pytest.fixture
def auth_headers_b3(test_user_b3: User) -> dict:
    """Generate auth headers for B3 tests (returns dict directly)"""
    token = create_access_token(test_user_b3.id)
    return {"Authorization": f"Bearer {token}"}


class TestWorkerRegistration:
    """Test Worker registration and persistence"""

    async def test_register_worker_creates_new(self, client: AsyncClient, worker_token: str):
        """POST /worker/register creates a new worker"""
        response = await client.post(
            "/worker/register",
            json={
                "worker_id": "gpu-1",
                "capabilities": ["video_generation"],
                "model_versions": {"stable_diffusion": "2.1"},
                "available_vram_mib": 8192,
                "max_concurrency": 2
            },
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["worker_id"] == "gpu-1"
        assert data["enabled"] is True

    async def test_register_worker_upserts_existing(
        self, client: AsyncClient, worker_token: str, db: AsyncSession
    ):
        """POST /worker/register upserts existing worker"""
        # First registration
        await client.post(
            "/worker/register",
            json={
                "worker_id": "gpu-2",
                "capabilities": ["video_generation"],
                "model_versions": {},
                "available_vram_mib": 4096,
                "max_concurrency": 1
            },
            headers={"X-Worker-Token": worker_token}
        )

        # Second registration updates metadata
        response = await client.post(
            "/worker/register",
            json={
                "worker_id": "gpu-2",
                "capabilities": ["video_generation", "image_generation"],
                "model_versions": {"sd": "2.1"},
                "available_vram_mib": 8192,
                "max_concurrency": 3
            },
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["available_vram_mib"] == 8192
        assert data["max_concurrency"] == 3


class TestCapabilityAwareClaiming:
    """Test capability, VRAM, and concurrency-aware task claiming"""

    async def test_final_generation_claim_uses_original_queue_time_then_id(
        self, db: AsyncSession
    ):
        from app.models.task import TaskType
        from app.services.task_dispatcher import find_and_claim_task

        users = [
            User(email=f"fifo-{number}@example.com", hashed_password="unused")
            for number in range(3)
        ]
        worker = Worker(
            worker_id="fifo-worker",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=3,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc),
        )
        db.add_all([*users, worker])
        await db.flush()
        same_time = datetime(2026, 8, 16, tzinfo=timezone.utc)
        created_base = datetime(2026, 8, 17, tzinfo=timezone.utc)
        tasks = [
            Task(
                owner_user_id=user.id,
                task_type=TaskType.VIDEO_GENERATION,
                status=TaskStatus.PENDING,
                required_capability="video_generation",
                input_data="{}",
                original_queued_at=(
                    same_time + timedelta(seconds=1) if number == 0 else same_time
                ),
                created_at=created_base + timedelta(seconds=number),
                stage="queued",
            )
            for number, user in enumerate(users)
        ]
        db.add_all(tasks)
        await db.commit()

        claimed = [
            (await find_and_claim_task(db, worker.worker_id, 300))[0].id
            for _ in tasks
        ]

        assert claimed == [tasks[1].id, tasks[2].id, tasks[0].id]

    async def test_final_generation_allows_only_one_processing_task_per_user(
        self, db: AsyncSession
    ):
        from app.models.task import TaskType
        from app.services.task_dispatcher import find_and_claim_task

        owner = User(email="single-processing@example.com", hashed_password="unused")
        other = User(email="single-processing-other@example.com", hashed_password="unused")
        worker = Worker(
            worker_id="single-processing-worker",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc),
        )
        db.add_all([owner, other, worker])
        await db.flush()
        first = Task(
            owner_user_id=owner.id,
            task_type=TaskType.VIDEO_GENERATION,
            status=TaskStatus.PENDING,
            required_capability="video_generation",
            input_data="{}",
        )
        blocked = Task(
            owner_user_id=owner.id,
            task_type=TaskType.VIDEO_GENERATION,
            status=TaskStatus.PENDING,
            required_capability="video_generation",
            input_data="{}",
        )
        other_task = Task(
            owner_user_id=other.id,
            task_type=TaskType.VIDEO_GENERATION,
            status=TaskStatus.PENDING,
            required_capability="video_generation",
            input_data="{}",
        )
        db.add_all([first, blocked, other_task])
        await db.commit()

        first_claim = await find_and_claim_task(db, worker.worker_id, 300)
        second_claim = await find_and_claim_task(db, worker.worker_id, 300)

        assert first_claim is not None and first_claim[0].id == first.id
        assert second_claim is not None and second_claim[0].id == other_task.id
        await db.refresh(blocked)
        assert blocked.status == TaskStatus.PENDING

    async def test_disabled_worker_cannot_claim(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Disabled worker cannot claim tasks"""
        # Register and disable worker
        worker = Worker(
            worker_id="disabled-gpu",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=False,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        # Create task
        await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )

        # Attempt claim
        response = await client.post(
            "/worker/claim",
            json={"worker_id": "disabled-gpu", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 404
        assert "没有可用任务" in response.json()["detail"]

    async def test_missing_capability_blocks_claim(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Worker without required capability cannot claim task"""
        # Register worker without video capability
        worker = Worker(
            worker_id="image-gpu",
            capabilities_json='["image_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        # Create task requiring video_generation
        await client.post(
            "/tasks",
            json={
                "task_type": "video_generation",
                "input_data": {"prompt": "test"},
                "required_capability": "video_generation"
            },
            headers=auth_headers_b3
        )

        # Attempt claim
        response = await client.post(
            "/worker/claim",
            json={"worker_id": "image-gpu", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 404

    async def test_insufficient_vram_blocks_claim(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Worker with insufficient VRAM cannot claim task"""
        # Register worker with 4GB VRAM
        worker = Worker(
            worker_id="low-vram-gpu",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=4096,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        # Create task requiring 8GB VRAM
        await client.post(
            "/tasks",
            json={
                "task_type": "video_generation",
                "input_data": {"prompt": "test"},
                "required_vram_mib": 8192
            },
            headers=auth_headers_b3
        )

        # Attempt claim
        response = await client.post(
            "/worker/claim",
            json={"worker_id": "low-vram-gpu", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 404

    async def test_concurrency_saturation_blocks_claim(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Worker at max concurrency cannot claim more tasks"""
        # Register worker with max_concurrency=1, active_tasks=1
        worker = Worker(
            worker_id="saturated-gpu",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=1,
            active_tasks=1,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        # Create task
        await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )

        # Attempt claim
        response = await client.post(
            "/worker/claim",
            json={"worker_id": "saturated-gpu", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 404


class TestLeaseTokenEnforcement:
    """Test lease token generation and enforcement"""

    async def test_claim_assigns_lease_token(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Successful claim assigns a random lease token"""
        # Register worker
        worker = Worker(
            worker_id="token-gpu",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        # Create task
        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        # Claim task
        claim_response = await client.post(
            "/worker/claim",
            json={"worker_id": "token-gpu", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        assert claim_response.status_code == 200
        lease_token = claim_response.json()["lease_token"]
        assert lease_token is not None
        assert len(lease_token) >= 32  # Cryptographically random

    async def test_heartbeat_requires_matching_lease_token(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Heartbeat requires matching lease token"""
        # Register and claim
        worker = Worker(
            worker_id="heartbeat-gpu",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        claim_response = await client.post(
            "/worker/claim",
            json={"worker_id": "heartbeat-gpu", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        lease_token = claim_response.json()["lease_token"]

        # Heartbeat with wrong token
        response = await client.post(
            f"/worker/tasks/{task_id}/heartbeat",
            json={
                "worker_id": "heartbeat-gpu",
                "lease_token": "wrong-token",
                "progress": 50,
                "lease_duration_seconds": 300
            },
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 403

        # Heartbeat with correct token succeeds
        response = await client.post(
            f"/worker/tasks/{task_id}/heartbeat",
            json={
                "worker_id": "heartbeat-gpu",
                "lease_token": lease_token,
                "progress": 50,
                "lease_duration_seconds": 300
            },
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 204


class TestActiveTaskCount:
    """Test active_tasks counter management"""

    async def test_claim_increments_active_count(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Claiming a task increments active_tasks"""
        worker = Worker(
            worker_id="count-gpu",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=5,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )

        await client.post(
            "/worker/claim",
            json={"worker_id": "count-gpu", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )

        await db.refresh(worker)
        assert worker.active_tasks == 1

    async def test_complete_decrements_active_count(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Completing a task decrements active_tasks"""
        worker = Worker(
            worker_id="complete-gpu",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=5,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )

        claim_response = await client.post(
            "/worker/claim",
            json={"worker_id": "complete-gpu", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        task_id = claim_response.json()["task_id"]
        lease_token = claim_response.json()["lease_token"]

        await client.post(
            f"/worker/tasks/{task_id}/complete",
            json={
                "worker_id": "complete-gpu",
                "lease_token": lease_token,
                "output_data": {"url": "s3://result"}
            },
            headers={"X-Worker-Token": worker_token}
        )

        await db.refresh(worker)
        assert worker.active_tasks == 0


class TestTaskCancellation:
    """Test task cancellation logic"""

    async def test_cancel_pending_task_immediate(
        self, client: AsyncClient, auth_headers_b3: dict, db: AsyncSession
    ):
        """Cancelling pending task transitions to cancelled immediately"""
        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        response = await client.post(
            f"/tasks/{task_id}/cancel",
            headers=auth_headers_b3
        )
        assert response.status_code == 204

        status_response = await client.get(f"/tasks/{task_id}", headers=auth_headers_b3)
        assert status_response.json()["status"] == "cancelled"
        assert status_response.json()["stage"] == "cancelled"
        assert status_response.json()["completed_at"] is not None

    async def test_cancel_processing_task_sets_flag(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Cancelling processing task sets cancel_requested flag"""
        worker = Worker(
            worker_id="cancel-gpu",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        await client.post(
            "/worker/claim",
            json={"worker_id": "cancel-gpu", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )

        cancel_response = await client.post(
            f"/tasks/{task_id}/cancel",
            headers=auth_headers_b3
        )
        assert cancel_response.status_code == 204

        # Task still processing but cancel_requested=True
        from sqlalchemy import select
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        assert task.status == TaskStatus.PROCESSING
        assert task.cancel_requested is True


class TestIdempotency:
    """Test per-owner idempotent task submission"""

    async def test_same_owner_same_key_returns_existing(
        self, client: AsyncClient, auth_headers_b3: dict
    ):
        """Same owner + idempotency_key returns existing task"""
        response1 = await client.post(
            "/tasks",
            json={
                "task_type": "video_generation",
                "input_data": {"prompt": "test"},
                "idempotency_key": "unique-op-123"
            },
            headers=auth_headers_b3
        )
        task_id1 = response1.json()["id"]

        response2 = await client.post(
            "/tasks",
            json={
                "task_type": "video_generation",
                "input_data": {"prompt": "different"},
                "idempotency_key": "unique-op-123"
            },
            headers=auth_headers_b3
        )
        task_id2 = response2.json()["id"]

        assert task_id1 == task_id2

    async def test_different_owner_same_key_creates_new(
        self, client: AsyncClient, db: AsyncSession
    ):
        """Different owner can reuse idempotency_key"""
        from app.models.user import User
        from app.services.password import hash_password
        from app.services.token import create_access_token

        # Create two users
        user1 = User(email="user1@test.com", hashed_password=hash_password("pass1"))
        user2 = User(email="user2@test.com", hashed_password=hash_password("pass2"))
        db.add_all([user1, user2])
        await db.commit()
        await db.refresh(user1)
        await db.refresh(user2)

        # Create tokens for both users
        token1 = create_access_token(user1.id)
        token2 = create_access_token(user2.id)

        # Both create task with same key
        response1 = await client.post(
            "/tasks",
            json={
                "task_type": "video_generation",
                "input_data": {"prompt": "test"},
                "idempotency_key": "shared-key"
            },
            headers={"Authorization": f"Bearer {token1}"}
        )
        task_id1 = response1.json()["id"]

        response2 = await client.post(
            "/tasks",
            json={
                "task_type": "video_generation",
                "input_data": {"prompt": "test"},
                "idempotency_key": "shared-key"
            },
            headers={"Authorization": f"Bearer {token2}"}
        )
        task_id2 = response2.json()["id"]

        assert task_id1 != task_id2


class TestLeaseReclaimAccounting:
    """Test correct worker counter accounting during lease reclaim"""

    async def test_second_expired_generation_lease_becomes_terminal(
        self, db: AsyncSession
    ):
        from app.models.task import TaskType
        from app.services.task_dispatcher import find_and_claim_task

        owner = User(email="expired-terminal@example.com", hashed_password="unused")
        old_worker = Worker(
            worker_id="expired-terminal-old",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=1,
            active_tasks=1,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc),
        )
        replacement = Worker(
            worker_id="expired-terminal-replacement",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=1,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc),
        )
        db.add_all([owner, old_worker, replacement])
        await db.flush()
        task = Task(
            owner_user_id=owner.id,
            task_type=TaskType.VIDEO_GENERATION,
            status=TaskStatus.PROCESSING,
            required_capability="video_generation",
            input_data="{}",
            retry_count=1,
            worker_id=old_worker.worker_id,
            lease_token="second-expired-token",
            lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            stage="render",
        )
        db.add(task)
        await db.commit()

        claim = await find_and_claim_task(db, replacement.worker_id, 300)

        assert claim is None
        await db.refresh(task)
        await db.refresh(old_worker)
        assert task.status == TaskStatus.FAILED
        assert task.retry_count == 1
        assert task.stage == "failed"
        assert task.worker_id is None
        assert task.lease_token is None
        assert old_worker.active_tasks == 0

    async def test_expired_lease_reclaim_rebalances_counters(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """When worker B reclaims worker A's expired task, A decrements and B increments"""
        # Create worker A with active_tasks=1
        worker_a = Worker(
            worker_id="worker-a",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=1,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker_a)
        await db.commit()

        # Create an expired task owned by worker A
        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        # Manually assign to worker A and expire it
        from sqlalchemy import select
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        task.status = TaskStatus.PROCESSING
        task.worker_id = "worker-a"
        task.lease_token = "old-token"
        task.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=60)
        await db.commit()

        # Create worker B
        worker_b = Worker(
            worker_id="worker-b",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker_b)
        await db.commit()

        # Worker B reclaims the expired task
        response = await client.post(
            "/worker/claim",
            json={"worker_id": "worker-b", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 200

        # Check counters: A should decrement to 0, B should increment to 1
        await db.refresh(worker_a)
        await db.refresh(worker_b)
        assert worker_a.active_tasks == 0, "Worker A should decrement when task is reclaimed"
        assert worker_b.active_tasks == 1, "Worker B should increment when reclaiming task"

    async def test_same_worker_reclaim_does_not_double_increment(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """When saturated worker reclaims its own expired task, count should not increase"""
        # Create worker at max_concurrency=1, active_tasks=1
        worker = Worker(
            worker_id="saturated-worker",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=1,
            active_tasks=1,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        # Create an expired task owned by the same worker
        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        from sqlalchemy import select
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        task.status = TaskStatus.PROCESSING
        task.worker_id = "saturated-worker"
        task.lease_token = "old-token"
        task.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=60)
        await db.commit()

        # Same worker reclaims its expired task (allowed at saturation)
        response = await client.post(
            "/worker/claim",
            json={"worker_id": "saturated-worker", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 200

        # Count should remain 1 (not increment to 2)
        await db.refresh(worker)
        assert worker.active_tasks == 1, "Same worker reclaim should not double-increment"


class TestTerminalTransitionAtomicity:
    """Test complete/fail operations are atomic with worker counter decrement"""

    async def test_complete_clears_lease_token(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Completing a task clears the lease_token"""
        worker = Worker(
            worker_id="token-clear-worker",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )

        claim_response = await client.post(
            "/worker/claim",
            json={"worker_id": "token-clear-worker", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        task_id = claim_response.json()["task_id"]
        lease_token = claim_response.json()["lease_token"]

        await client.post(
            f"/worker/tasks/{task_id}/complete",
            json={
                "worker_id": "token-clear-worker",
                "lease_token": lease_token,
                "output_data": {"url": "s3://result"}
            },
            headers={"X-Worker-Token": worker_token}
        )

        # Verify lease_token is cleared
        from sqlalchemy import select
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        assert task.lease_token is None, "Terminal transition must clear lease_token"

    async def test_fail_clears_lease_token(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Failing a task clears the lease_token"""
        worker = Worker(
            worker_id="fail-worker",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )

        claim_response = await client.post(
            "/worker/claim",
            json={"worker_id": "fail-worker", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        task_id = claim_response.json()["task_id"]
        lease_token = claim_response.json()["lease_token"]

        await client.post(
            f"/worker/tasks/{task_id}/fail",
            json={
                "worker_id": "fail-worker",
                "lease_token": lease_token,
                "error_message": "test error"
            },
            headers={"X-Worker-Token": worker_token}
        )

        # Verify lease_token is cleared
        from sqlalchemy import select
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        assert task.lease_token is None, "Terminal transition must clear lease_token"


class TestIntegrityErrorIdempotency:
    """Test IntegrityError handling only recovers for non-null idempotency keys"""

    async def test_integrity_error_without_key_is_not_masked(self):
        """An unrelated integrity error must not return an arbitrary NULL-key task"""
        from unittest.mock import AsyncMock, MagicMock

        from sqlalchemy.exc import IntegrityError

        from app.api.tasks import create_task
        from app.models.task import TaskType
        from app.schemas.task import TaskCreateRequest

        db = MagicMock(spec=AsyncSession)
        db.commit = AsyncMock(
            side_effect=IntegrityError("insert task", {}, Exception("constraint"))
        )
        db.rollback = AsyncMock()
        db.execute = AsyncMock()
        user = User(id=1, email="integrity@test.com", hashed_password="hash")
        request = TaskCreateRequest(
            task_type=TaskType.VIDEO_GENERATION,
            input_data={"prompt": "test"},
        )

        with pytest.raises(IntegrityError):
            await create_task(request=request, current_user=user, db=db)

        db.rollback.assert_awaited_once()
        db.execute.assert_not_awaited()

    async def test_idempotency_key_integrity_error_recovers(
        self, client: AsyncClient, auth_headers_b3: dict
    ):
        """IntegrityError with non-null idempotency_key returns existing task"""
        # Create first task with idempotency key
        response1 = await client.post(
            "/tasks",
            json={
                "task_type": "video_generation",
                "input_data": {"prompt": "first"},
                "idempotency_key": "test-key-123"
            },
            headers=auth_headers_b3
        )
        assert response1.status_code == 201
        task_id1 = response1.json()["id"]

        # Create second task with same idempotency key - should return existing
        response2 = await client.post(
            "/tasks",
            json={
                "task_type": "video_generation",
                "input_data": {"prompt": "second"},
                "idempotency_key": "test-key-123"
            },
            headers=auth_headers_b3
        )
        assert response2.status_code in (200, 201)
        assert response2.json()["id"] == task_id1


class TestTaskSchedulingValidation:
    """Task scheduling fields must match their persisted column contracts"""

    @pytest.mark.parametrize(
        "field,value",
        [
            ("idempotency_key", ""),
            ("idempotency_key", "x" * 256),
            ("required_capability", ""),
            ("required_capability", "x" * 101),
            ("required_vram_mib", -1),
        ],
    )
    async def test_invalid_scheduling_field_is_rejected(
        self,
        client: AsyncClient,
        auth_headers_b3: dict,
        field: str,
        value,
    ):
        payload = {
            "task_type": "video_generation",
            "input_data": {"prompt": "test"},
            field: value,
        }

        response = await client.post("/tasks", json=payload, headers=auth_headers_b3)

        assert response.status_code == 422

    async def test_timezone_aware_datetime_columns_have_timezone_true(self):
        """Task absolute-time columns must have timezone=True to accept aware datetimes"""
        assert Task.__table__.c.lease_expires_at.type.timezone is True
        assert Task.__table__.c.started_at.type.timezone is True
        assert Task.__table__.c.completed_at.type.timezone is True


class TestConcurrentDatabaseRaces:
    """Test concurrent database operations for race conditions"""

    async def test_concurrent_worker_registration_leaves_one_row(
        self, client: AsyncClient, worker_token: str, db: AsyncSession
    ):
        """Two concurrent first registrations of same worker leave one row and both succeed"""
        import asyncio

        worker_id = "race-worker-001"
        request_payload = {
            "worker_id": worker_id,
            "capabilities": ["video_generation"],
            "model_versions": {"sd": "2.1"},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        }

        # Launch two concurrent registrations
        responses = await asyncio.gather(
            client.post("/worker/register", json=request_payload, headers={"X-Worker-Token": worker_token}),
            client.post("/worker/register", json=request_payload, headers={"X-Worker-Token": worker_token}),
            return_exceptions=True
        )

        # Both should succeed
        assert all(not isinstance(r, Exception) for r in responses), f"One registration failed: {responses}"
        assert all(r.status_code == 200 for r in responses), f"Status codes: {[r.status_code for r in responses]}"

        # Only one row should exist
        result = await db.execute(select(Worker).where(Worker.worker_id == worker_id))
        workers = result.scalars().all()
        assert len(workers) == 1, f"Expected 1 worker row, found {len(workers)}"

    async def test_concurrent_task_submission_with_idempotency_key_returns_one_logical_row(
        self, client: AsyncClient, auth_headers_b3: dict, db: AsyncSession
    ):
        """Two concurrent task submissions with same owner/idempotency key return one logical task"""
        import asyncio

        idempotency_key = "race-key-001"
        request_payload = {
            "task_type": "video_generation",
            "input_data": {"prompt": "test"},
            "idempotency_key": idempotency_key
        }

        # Launch two concurrent task creations
        responses = await asyncio.gather(
            client.post("/tasks", json=request_payload, headers=auth_headers_b3),
            client.post("/tasks", json=request_payload, headers=auth_headers_b3),
            return_exceptions=True
        )

        # Both should succeed
        assert all(not isinstance(r, Exception) for r in responses), f"One submission failed: {responses}"
        assert all(r.status_code in (200, 201) for r in responses), f"Status codes: {[r.status_code for r in responses]}"

        # Both should return the same task ID
        task_ids = [r.json()["id"] for r in responses]
        assert task_ids[0] == task_ids[1], f"Expected same task ID, got {task_ids}"

    async def test_cancel_claim_race_does_not_leak_active_count(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Cancel and claim racing on pending task should not leak active_tasks counter"""
        import asyncio

        # Create worker
        worker = Worker(
            worker_id="race-cancel-claim",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=5,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        # Create pending task
        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        # Race cancel and claim
        results = await asyncio.gather(
            client.post(f"/tasks/{task_id}/cancel", headers=auth_headers_b3),
            client.post("/worker/claim", json={"worker_id": "race-cancel-claim", "lease_duration_seconds": 300}, headers={"X-Worker-Token": worker_token}),
            return_exceptions=True
        )

        assert not isinstance(results[0], Exception)
        assert results[0].status_code == 204
        assert not isinstance(results[1], Exception)
        assert results[1].status_code in (200, 404)

        # Check final state consistency
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        await db.refresh(worker)

        if task.status == TaskStatus.CANCELLED:
            assert worker.active_tasks == 0, "Cancelled task should not increment active_tasks"
        elif task.status == TaskStatus.PROCESSING:
            assert task.cancel_requested is True
            assert worker.active_tasks == 1, "Claimed task should remain counted until worker exits"
        else:
            pytest.fail(f"Unexpected race result: {task.status}")

    async def test_stale_heartbeat_does_not_overwrite_terminal_state(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Stale heartbeat racing with complete should not overwrite terminal state"""
        import asyncio

        # Create worker and claim task
        worker = Worker(
            worker_id="stale-heartbeat-worker",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        claim_response = await client.post(
            "/worker/claim",
            json={"worker_id": "stale-heartbeat-worker", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        lease_token = claim_response.json()["lease_token"]

        # Race heartbeat and complete
        results = await asyncio.gather(
            client.post(
                f"/worker/tasks/{task_id}/heartbeat",
                json={"worker_id": "stale-heartbeat-worker", "lease_token": lease_token, "progress": 50, "lease_duration_seconds": 300},
                headers={"X-Worker-Token": worker_token}
            ),
            client.post(
                f"/worker/tasks/{task_id}/complete",
                json={"worker_id": "stale-heartbeat-worker", "lease_token": lease_token, "output_data": {"result": "ok"}},
                headers={"X-Worker-Token": worker_token}
            ),
            return_exceptions=True
        )

        # One should succeed, one should fail
        # Final state must be completed
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        assert task.status == TaskStatus.COMPLETED, f"Task should be completed, got {task.status}"
        assert task.lease_token is None, "Completed task should have null lease_token"
        await db.refresh(worker)
        assert worker.active_tasks == 0, "Worker should have 0 active tasks after completion"

    async def test_cancel_requested_task_cannot_be_claimed(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Task with cancel_requested=True should never be claimed or reclaimed"""
        # Create worker
        worker = Worker(
            worker_id="cancel-block-worker",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        # Create and claim task
        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        await client.post(
            "/worker/claim",
            json={"worker_id": "cancel-block-worker", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )

        # Set cancel_requested and expire lease
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        task.cancel_requested = True
        task.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=60)
        await db.commit()

        # Attempt reclaim - should fail to find task
        response = await client.post(
            "/worker/claim",
            json={"worker_id": "cancel-block-worker", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        assert response.status_code == 404, "Should not claim cancel_requested task"

    async def test_two_workers_racing_for_one_task_exactly_one_wins(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict
    ):
        """Two enabled compatible workers racing for one pending task: exactly one wins"""
        import asyncio

        # Create two enabled workers with identical capability/VRAM
        worker_1 = Worker(
            worker_id="race-winner-1",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        worker_2 = Worker(
            worker_id="race-winner-2",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add_all([worker_1, worker_2])
        await db.commit()

        # Create one pending task
        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "race"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        # Both workers race to claim the same task
        results = await asyncio.gather(
            client.post(
                "/worker/claim",
                json={"worker_id": "race-winner-1", "lease_duration_seconds": 300},
                headers={"X-Worker-Token": worker_token}
            ),
            client.post(
                "/worker/claim",
                json={"worker_id": "race-winner-2", "lease_duration_seconds": 300},
                headers={"X-Worker-Token": worker_token}
            ),
            return_exceptions=True
        )

        # Both requests must succeed (no exceptions)
        assert all(not isinstance(r, Exception) for r in results), f"Race raised exception: {results}"

        # Exactly one 200, exactly one 404
        status_codes = [r.status_code for r in results]
        assert status_codes.count(200) == 1, f"Expected exactly one 200, got {status_codes}"
        assert status_codes.count(404) == 1, f"Expected exactly one 404, got {status_codes}"

        # Identify winner
        winner_response = results[0] if results[0].status_code == 200 else results[1]
        winner_id = winner_response.json()["task_id"]
        winner_worker = "race-winner-1" if results[0].status_code == 200 else "race-winner-2"
        loser_worker = "race-winner-2" if winner_worker == "race-winner-1" else "race-winner-1"

        # Verify task state
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        assert task.status == TaskStatus.PROCESSING
        assert task.worker_id == winner_worker
        assert task.lease_token is not None

        # Verify worker counts
        await db.refresh(worker_1)
        await db.refresh(worker_2)
        winner_obj = worker_1 if winner_worker == "race-winner-1" else worker_2
        loser_obj = worker_2 if winner_worker == "race-winner-1" else worker_1

        assert winner_obj.active_tasks == 1, f"Winner should have 1 active task"
        assert loser_obj.active_tasks == 0, f"Loser should have 0 active tasks"

        # Total active count across both workers must be 1
        total_active = worker_1.active_tasks + worker_2.active_tasks
        assert total_active == 1, f"Total active_tasks must be 1, got {total_active}"

    @pytest.mark.parametrize("terminal_endpoint", ["complete", "fail"])
    async def test_cancel_vs_terminal_race_settles_correctly(
        self, client: AsyncClient, worker_token: str, db: AsyncSession, auth_headers_b3: dict, terminal_endpoint: str
    ):
        """
        True concurrent race: HTTP POST /tasks/{id}/cancel vs worker terminal endpoint.

        Race real authenticated cancel against worker complete/fail. One terminal state wins,
        lease/expiry nulled, worker count exactly 0. Both requests return allowed status codes.
        """
        import asyncio

        # Register worker
        worker = Worker(
            worker_id=f"race-cancel-{terminal_endpoint}",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        await db.commit()

        # Create and claim task
        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "race"}},
            headers=auth_headers_b3
        )
        task_id = task_response.json()["id"]

        claim_response = await client.post(
            "/worker/claim",
            json={"worker_id": f"race-cancel-{terminal_endpoint}", "lease_duration_seconds": 300},
            headers={"X-Worker-Token": worker_token}
        )
        lease_token = claim_response.json()["lease_token"]

        # Race authenticated cancel vs worker terminal
        if terminal_endpoint == "complete":
            worker_payload = {
                "worker_id": f"race-cancel-{terminal_endpoint}",
                "lease_token": lease_token,
                "output_data": {"result": "done"}
            }
        else:  # fail
            worker_payload = {
                "worker_id": f"race-cancel-{terminal_endpoint}",
                "lease_token": lease_token,
                "error_message": "simulated error"
            }

        results = await asyncio.gather(
            client.post(f"/tasks/{task_id}/cancel", headers=auth_headers_b3),
            client.post(
                f"/worker/tasks/{task_id}/{terminal_endpoint}",
                json=worker_payload,
                headers={"X-Worker-Token": worker_token}
            ),
            return_exceptions=True
        )

        # Both must complete without exceptions
        assert all(not isinstance(r, Exception) for r in results), f"Race raised exception: {results}"

        cancel_status = results[0].status_code
        terminal_status = results[1].status_code

        # Verify allowed status codes per approved plan
        assert cancel_status in (204, 400), f"Cancel returned {cancel_status}, expected 204 or 400"
        assert terminal_status in (204, 409), f"Terminal returned {terminal_status}, expected 204 or 409"

        # Verify final invariants
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()

        # Task must be in one allowed terminal state based on endpoint
        if terminal_endpoint == "complete":
            allowed_terminal = {TaskStatus.CANCELLED, TaskStatus.COMPLETED}
        else:  # fail
            allowed_terminal = {TaskStatus.CANCELLED, TaskStatus.FAILED}
        assert task.status in allowed_terminal, f"Task ended in {task.status}, expected one of {allowed_terminal}"

        # Lease must be cleared
        assert task.lease_token is None, "Terminal task must have null lease_token"
        assert task.lease_expires_at is None, "Terminal task must have null lease_expires_at"

        # Worker count must be exactly 0
        await db.refresh(worker)
        assert worker.active_tasks == 0, f"Worker must have 0 active tasks, got {worker.active_tasks}"


class TestExpiredCancellationRecovery:
    """Test B3 Task 2: settle expired cancelled leases before claim"""

    @pytest.mark.parametrize("task_capability", [
        "video_generation",   # Compatible with replacement worker
        "image_generation",  # Incompatible with replacement worker
    ])
    async def test_settles_expired_cancel_before_claim_ignores_capability(
        self, db: AsyncSession, test_user_b3: User, task_capability: str
    ):
        """find_and_claim_task settles expired cancelled tasks before claiming,
        ignoring capability/VRAM filters during cleanup
        """
        from app.services.task_dispatcher import find_and_claim_task

        now = datetime.now(timezone.utc)

        # Create old worker owning expired cancelled task
        old_worker = Worker(
            worker_id="old-worker",
            capabilities_json='["video_generation", "image_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=1,
            enabled=True,
            last_seen_at=now
        )
        db.add(old_worker)
        await db.commit()

        # Create expired PROCESSING task with cancel_requested=True
        expired_cancelled_task = Task(
            task_type="video_generation",
            input_data='{"prompt": "expired"}',
            status=TaskStatus.PROCESSING,
            worker_id="old-worker",
            lease_token="expired-token",
            lease_expires_at=now - timedelta(seconds=120),
            started_at=now - timedelta(seconds=600),
            cancel_requested=True,
            required_capability=task_capability,
            owner_user_id=test_user_b3.id
        )
        db.add(expired_cancelled_task)
        await db.commit()
        await db.refresh(expired_cancelled_task)

        # Create new replacement worker with only video_generation capability
        replacement_worker = Worker(
            worker_id="replacement-worker",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=now
        )
        db.add(replacement_worker)
        await db.commit()

        # Create separate PENDING task compatible with replacement worker
        pending_task = Task(
            task_type="video_generation",
            input_data='{"prompt": "pending"}',
            status=TaskStatus.PENDING,
            required_capability="video_generation",
            owner_user_id=test_user_b3.id,
            created_at=now + timedelta(seconds=1)
        )
        db.add(pending_task)
        await db.commit()
        await db.refresh(pending_task)
        pending_task_id = pending_task.id

        # Call find_and_claim_task for replacement worker
        result = await find_and_claim_task(db, "replacement-worker", 300)

        # MUST return the PENDING task, not None
        assert result is not None, "Should settle expired cancellation and claim pending task"
        claimed_task, _lease_token = result
        assert claimed_task.id == pending_task_id, "Should claim the separate pending task"

        # Verify expired cancelled task is now CANCELLED
        await db.refresh(expired_cancelled_task)
        assert expired_cancelled_task.status == TaskStatus.CANCELLED
        assert expired_cancelled_task.completed_at is not None
        assert expired_cancelled_task.lease_token is None
        assert expired_cancelled_task.lease_expires_at is None

        # Verify old worker counter decremented
        await db.refresh(old_worker)
        assert old_worker.active_tasks == 0, "Old worker should release the cancelled task slot"

        # Verify replacement worker counter incremented for the claimed task
        await db.refresh(replacement_worker)
        assert replacement_worker.active_tasks == 1, "Replacement worker should count the new claim"


class TestIdentityMapRefresh:
    """Test that locked worker reselect refreshes identity-mapped objects"""

    async def test_find_and_claim_sees_concurrent_worker_disable(
        self, db: AsyncSession, auth_headers_b3: dict, client: AsyncClient, engine
    ):
        """
        Regression test: find_and_claim_task must see concurrent Worker.enabled changes.

        Root cause: AsyncSession(expire_on_commit=False) loads Worker snapshot, then
        a locked reselect of the same primary key returns stale identity-map state
        unless populate_existing=True refreshes it.

        Scenario:
        1. Create enabled Worker and pending Task
        2. Session A begins find_and_claim_task (loads Worker snapshot into identity map)
        3. Between snapshot read and locked reselect, Session B disables Worker and commits
        4. Session A's locked reselect MUST see enabled=False and reject the claim
        5. Without populate_existing=True, stale identity map causes incorrect claim
        """
        from sqlalchemy.ext.asyncio import async_sessionmaker
        from app.services.task_dispatcher import find_and_claim_task

        # Create enabled worker and pending task
        worker = Worker(
            worker_id="identity-refresh-test",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=2,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc)
        )
        db.add(worker)
        task_response = await client.post(
            "/tasks",
            json={"task_type": "video_generation", "input_data": {"prompt": "test"}},
            headers=auth_headers_b3
        )
        await db.commit()
        task_id = task_response.json()["id"]

        # Create sessionmaker with expire_on_commit=False (matches production)
        SessionFactory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        # Session A: Pre-load worker into identity map, then disable it concurrently
        async with SessionFactory() as session_a:
            # Step 1: Load worker snapshot (enters identity map)
            result = await session_a.execute(
                select(Worker).where(Worker.worker_id == "identity-refresh-test")
            )
            snapshot = result.scalar_one()
            assert snapshot.enabled is True, "Snapshot should show enabled=True"

            # Step 2: Concurrent Session B disables the worker
            async with SessionFactory() as session_b:
                result_b = await session_b.execute(
                    select(Worker).where(Worker.worker_id == "identity-refresh-test")
                )
                worker_b = result_b.scalar_one()
                worker_b.enabled = False
                await session_b.commit()

            # Step 3: Call find_and_claim_task in Session A
            # The function will do a locked reselect of the same Worker
            result = await find_and_claim_task(session_a, "identity-refresh-test", 300)

        # CRITICAL ASSERTION: Claim MUST fail because Worker was disabled
        # Without populate_existing=True: result is NOT None (bug: stale identity map)
        # With populate_existing=True: result is None (correct: fresh database state)
        assert result is None, (
            "find_and_claim_task MUST reject disabled Worker even when identity map is stale. "
            "This proves populate_existing=True is required in locked Worker reselect."
        )

        # Verify final state: task unclaimed, worker counter unchanged
        await db.refresh(worker)
        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one()
        assert task.status == TaskStatus.PENDING
        assert worker.active_tasks == 0
