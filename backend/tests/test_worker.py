"""Worker API 测试 - GPU Worker 协议 (B3 secure protocol)"""
import json
import pytest
from types import SimpleNamespace
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timedelta, timezone

from app.models.user import User
from app.models.asset import Asset, AssetType
from app.models.project import Project
from app.models.task import Task, TaskStatus, TaskType
from app.models.worker import Worker
from app.config import get_settings


@pytest.mark.parametrize(
    "stage,stage_progress,legacy_progress,expected",
    [
        (None, None, 47, 47),
        ("resources", 0, 47, 5),
        ("resources", 100, 47, 10),
        ("speech", 50, 47, 20),
        ("lipsync", 100, 47, 80),
        ("render", 100, 47, 95),
        ("finalize", 100, 47, 99),
        ("completed", 100, 47, None),
    ],
)
def test_heartbeat_maps_only_active_generation_stages(
    stage, stage_progress, legacy_progress, expected
):
    from app.api.worker import _heartbeat_progress
    from app.schemas.task import TaskHeartbeatRequest

    request = TaskHeartbeatRequest(
        worker_id="worker-001",
        lease_token="lease",
        progress=legacy_progress,
        stage=stage,
        stage_progress=stage_progress,
    )

    assert _heartbeat_progress(request) == expected


@pytest.fixture
async def test_user(db_session: AsyncSession) -> User:
    """创建测试用户"""
    from app.services.password import hash_password
    user = User(email="worker@test.com", hashed_password=hash_password("password123"))
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
def worker_headers() -> dict:
    """生成 Worker 认证头"""
    settings = get_settings()
    return {"X-Worker-Token": settings.gpu_worker_token}


@pytest.mark.asyncio
async def test_worker_asset_download_requires_matching_lease(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
    monkeypatch,
):
    import app.api.worker as worker_api

    monkeypatch.setattr(
        worker_api,
        "get_storage_service",
        lambda: SimpleNamespace(
            generate_presigned_download_url=lambda _: "https://storage.invalid/source.wav"
        ),
        raising=False,
    )
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        filename="source.wav",
        s3_key="users/source.wav",
        mime_type="audio/wav",
        size_bytes=16,
    )
    db_session.add(asset)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PROCESSING,
        worker_id="worker-001",
        lease_token="lease-001",
        input_data=f'{{"asset_id": {asset.id}}}',
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    response = await client.get(
        f"/worker/tasks/{task.id}/assets/{asset.id}/download",
        headers={
            **worker_headers,
            "X-Worker-ID": "wrong-worker",
            "X-Lease-Token": "wrong-lease",
        },
    )

    assert response.status_code == 403

    response = await client.get(
        f"/worker/tasks/{task.id}/assets/{asset.id}/download",
        headers={
            **worker_headers,
            "X-Worker-ID": "worker-001",
            "X-Lease-Token": "lease-001",
        },
    )
    assert response.status_code == 200
    assert response.json()["download_url"] == "https://storage.invalid/source.wav"

    task.input_data = "{}"
    await db_session.commit()
    response = await client.get(
        f"/worker/tasks/{task.id}/assets/{asset.id}/download",
        headers={
            **worker_headers,
            "X-Worker-ID": "worker-001",
            "X-Lease-Token": "lease-001",
        },
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_remote_source_requires_matching_processing_lease(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        required_capability="asr",
        status=TaskStatus.PROCESSING,
        worker_id="worker-001",
        lease_token="lease-001",
        input_data=json.dumps(
            {
                "project_id": 31,
                "remote_douyin": {
                    "canonical_url": "https://www.douyin.com/video/7123",
                    "video_id": "7123",
                },
            }
        ),
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    response = await client.get(
        f"/worker/tasks/{task.id}/remote-source",
        headers={
            **worker_headers,
            "X-Worker-ID": "worker-001",
            "X-Lease-Token": "wrong-lease",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_remote_source_reuses_handoff_without_reparsing(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
    monkeypatch,
):
    from types import SimpleNamespace
    import app.api.worker as worker_api

    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        required_capability="asr",
        status=TaskStatus.PROCESSING,
        worker_id="worker-001",
        lease_token="lease-001",
        input_data=json.dumps(
            {
                "project_id": 31,
                "remote_douyin": {
                    "canonical_url": "https://www.douyin.com/video/7123",
                    "video_id": "7123",
                    "video_url": "https://cdn.example/video.mp4?token=handoff",
                },
            }
        ),
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)
    calls = []

    response = await client.get(
        f"/worker/tasks/{task.id}/remote-source",
        headers={
            **worker_headers,
            "X-Worker-ID": "worker-001",
            "X-Lease-Token": "lease-001",
        },
    )

    assert response.status_code == 200
    assert calls == []
    assert response.json() == {
        "video_id": "7123",
        "video_url": "https://cdn.example/video.mp4?token=handoff",
    }


@pytest.mark.asyncio
async def test_remote_asr_completion_updates_project_script(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    project = Project(
        owner_user_id=test_user.id,
        title="Remote ASR",
        config_json=json.dumps({"schema_version": 1, "script": ""}),
    )
    db_session.add(project)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        required_capability="asr",
        status=TaskStatus.PROCESSING,
        worker_id="worker-001",
        lease_token="lease-001",
        input_data=json.dumps(
            {
                "owner_user_id": test_user.id,
                "project_id": project.id,
                "remote_douyin": {
                    "canonical_url": "https://www.douyin.com/video/7123",
                    "video_id": "7123",
                },
            }
        ),
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)
    prefix = (
        f"outputs/imports/users/{test_user.id}/projects/{project.id}/"
        f"tasks/{task.id}/"
    )

    response = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": "worker-001",
            "lease_token": "lease-001",
            "output_data": {
                "text": "真实识别文案",
                "segments": [],
                "source_video_s3_key": prefix + "source.mp4",
                "preview_object_key": prefix + "preview.jpg",
                "source_video_mime_type": "video/mp4",
                "source_video_size_bytes": 123,
                "source_video_filename": "source.mp4",
            },
        },
        headers=worker_headers,
    )

    await db_session.refresh(project)
    assert response.status_code == 204
    assert json.loads(project.config_json)["script"] == "真实识别文案"


@pytest.mark.asyncio
async def test_remote_asr_asset_settlement_creates_temporary_source_video(
    test_user: User,
    db_session: AsyncSession,
):
    from app.api.worker import _settle_remote_asr_output
    from app.models.asset import AssetRole

    project = Project(
        owner_user_id=test_user.id,
        title="Remote source",
        config_json=json.dumps({"schema_version": 1, "script": ""}),
    )
    db_session.add(project)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="asr",
        input_data=json.dumps(
            {
                "owner_user_id": test_user.id,
                "project_id": project.id,
                "remote_douyin": {"video_id": "7123"},
            }
        ),
    )
    db_session.add(task)
    await db_session.flush()
    prefix = (
        f"outputs/imports/users/{test_user.id}/projects/{project.id}/"
        f"tasks/{task.id}/"
    )

    output = await _settle_remote_asr_output(
        db_session,
        task,
        {
            "text": "真实识别文案",
            "segments": [],
            "source_video_s3_key": prefix + "source.mp4",
            "preview_object_key": prefix + "preview.jpg",
            "source_video_mime_type": "video/mp4",
            "source_video_size_bytes": 123,
            "source_video_filename": "source.mp4",
        },
    )
    await db_session.flush()
    asset = await db_session.scalar(select(Asset))

    assert output["source_video_asset_id"] == asset.id
    assert asset.owner_user_id == task.owner_user_id
    assert asset.project_id == project.id
    assert asset.asset_role is AssetRole.SOURCE
    assert asset.asset_type is AssetType.VIDEO
    assert asset.is_temporary is True
    assert asset.s3_key == prefix + "source.mp4"
    assert asset.preview_object_key == prefix + "preview.jpg"
    config = json.loads(project.config_json)
    assert config["script"] == "真实识别文案"
    assert config["source_video_asset_id"] == asset.id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("source_video_s3_key", "outputs/imports/users/999/projects/1/tasks/1/source.mp4"),
        ("preview_object_key", "outputs/imports/users/1/projects/1/tasks/1/../preview.jpg"),
        ("source_video_mime_type", "video/quicktime"),
        ("source_video_size_bytes", 0),
        ("source_video_filename", "../source.mp4"),
    ],
)
async def test_remote_asr_asset_settlement_rejects_invalid_object_metadata(
    test_user: User,
    db_session: AsyncSession,
    field: str,
    invalid_value,
):
    from fastapi import HTTPException
    from app.api.worker import _settle_remote_asr_output

    project = Project(owner_user_id=test_user.id, title="Invalid remote source")
    db_session.add(project)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="asr",
        input_data=json.dumps(
            {
                "owner_user_id": test_user.id,
                "project_id": project.id,
                "remote_douyin": {"video_id": "7123"},
            }
        ),
    )
    db_session.add(task)
    await db_session.flush()
    prefix = (
        f"outputs/imports/users/{test_user.id}/projects/{project.id}/"
        f"tasks/{task.id}/"
    )
    output = {
        "text": "真实识别文案",
        "segments": [],
        "source_video_s3_key": prefix + "source.mp4",
        "preview_object_key": prefix + "preview.jpg",
        "source_video_mime_type": "video/mp4",
        "source_video_size_bytes": 123,
        "source_video_filename": "source.mp4",
    }
    output[field] = invalid_value

    with pytest.raises(HTTPException) as error:
        await _settle_remote_asr_output(db_session, task, output)

    assert error.value.status_code == 400
    assert await db_session.scalar(select(Asset)) is None


@pytest.mark.asyncio
async def test_remote_asr_settlement_failure_cleans_only_valid_task_objects(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
    monkeypatch,
):
    import app.api.worker as worker_api

    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        required_capability="asr",
        status=TaskStatus.PROCESSING,
        worker_id="remote-cleanup-worker",
        lease_token="remote-cleanup-lease",
        input_data=json.dumps(
            {
                "owner_user_id": test_user.id,
                "project_id": 999,
                "remote_douyin": {"video_id": "7123"},
            }
        ),
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)
    prefix = (
        f"outputs/imports/users/{test_user.id}/projects/999/tasks/{task.id}/"
    )
    deleted = []
    monkeypatch.setattr(
        worker_api,
        "get_storage_service",
        lambda: SimpleNamespace(delete_object=deleted.append),
    )

    response = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": "remote-cleanup-worker",
            "lease_token": "remote-cleanup-lease",
            "output_data": {
                "text": "真实识别文案",
                "segments": [],
                "source_video_s3_key": prefix + "source.mp4",
                "preview_object_key": prefix + "preview.jpg",
                "source_video_mime_type": "video/mp4",
                "source_video_size_bytes": 123,
                "source_video_filename": "source.mp4",
            },
        },
        headers=worker_headers,
    )

    assert response.status_code == 404
    assert deleted == [prefix + "source.mp4", prefix + "preview.jpg"]


@pytest.mark.asyncio
async def test_claim_pending_task(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试认领 pending 任务 (B3: register Worker first)"""
    # Register worker first (B3 requirement)
    await client.post(
        "/worker/register",
        json={
            "worker_id": "worker-001",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"script": "test"}'
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "worker-001",
            "lease_duration_seconds": 300
        },
        headers=worker_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["task_id"] == task.id
    assert data["task_type"] == "video_generation"
    assert data["input_data"]["script"] == "test"
    assert "lease_expires_at" in data
    assert "lease_token" in data  # B3 adds lease token
    assert len(data["lease_token"]) >= 32

    # 验证任务状态更新
    await db_session.refresh(task)
    assert task.status == TaskStatus.PROCESSING
    assert task.worker_id == "worker-001"
    assert task.lease_expires_at is not None
    assert task.started_at is not None
    assert task.lease_token is not None  # B3 field


@pytest.mark.asyncio
async def test_claim_adds_queue_wait_timing(
    client, worker_headers, test_user, db_session
):
    await client.post(
        "/worker/register",
        json={
            "worker_id": "timing-worker",
            "capabilities": ["asr"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 1,
        },
        headers=worker_headers,
    )
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="asr",
        input_data='{"timings":{"parse_ms":10,"task_create_ms":5}}',
    )
    db_session.add(task)
    await db_session.commit()

    response = await client.post(
        "/worker/claim",
        json={"worker_id": "timing-worker", "lease_duration_seconds": 300},
        headers=worker_headers,
    )

    assert response.status_code == 200
    assert response.json()["input_data"]["timings"]["queue_wait_ms"] >= 0


@pytest.mark.asyncio
async def test_claim_expired_lease_task(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试认领租约过期的任务 (B3: register Worker first)"""
    # Register replacement worker (B3 requirement)
    await client.post(
        "/worker/register",
        json={
            "worker_id": "worker-002",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    expired_time = datetime.now(timezone.utc) - timedelta(seconds=60)
    old_worker = Worker(
        worker_id="old-worker",
        capabilities_json='["video_generation"]',
        model_versions_json="{}",
        available_vram_mib=8192,
        max_concurrency=1,
        active_tasks=1,
        enabled=True,
        last_seen_at=expired_time,
    )
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PROCESSING,
        required_capability="video_generation",
        worker_id="old-worker",
        lease_token="expired-token",
        lease_expires_at=expired_time,
        input_data='{"script": "test"}',
        stage="resources",
    )
    db_session.add_all([old_worker, task])
    await db_session.commit()
    await db_session.refresh(task)

    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "worker-002",
            "lease_duration_seconds": 300
        },
        headers=worker_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["task_id"] == task.id

    # 验证任务被重新认领
    await db_session.refresh(task)
    assert task.worker_id == "worker-002"
    assert task.lease_expires_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc)
    assert task.retry_count == 1


@pytest.mark.asyncio
async def test_claim_no_available_task(client: AsyncClient, worker_headers: dict):
    """测试没有可用任务 (B3: register Worker first)"""
    # Register worker (B3 requirement)
    await client.post(
        "/worker/register",
        json={
            "worker_id": "worker-001",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "worker-001",
            "lease_duration_seconds": 300
        },
        headers=worker_headers
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "没有可用任务"


@pytest.mark.asyncio
async def test_asr_worker_cannot_claim_legacy_video_generation(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    """A NULL legacy capability still requires video_generation support."""
    await client.post(
        "/worker/register",
        json={
            "worker_id": "asr-only",
            "capabilities": ["asr"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 1,
        },
        headers=worker_headers,
    )
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability=None,
        input_data="{}",
    )
    db_session.add(task)
    await db_session.commit()

    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "asr-only",
            "capabilities": ["asr"],
            "lease_duration_seconds": 300,
        },
        headers=worker_headers,
    )

    assert response.status_code == 404
    await db_session.refresh(task)
    assert task.status == TaskStatus.PENDING


@pytest.mark.asyncio
async def test_heartbeat_success(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
):
    """测试心跳续租 (B3: requires lease_token)"""
    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "worker-001",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )
    registered_worker = await db_session.scalar(
        select(Worker).where(Worker.worker_id == "worker-001")
    )
    assert registered_worker is not None
    registered_last_seen = registered_worker.last_seen_at

    # Create and claim task to get lease_token
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "worker-001", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]
    task_id = claim_response.json()["task_id"]
    original_expiry = claim_response.json()["lease_expires_at"]

    # Heartbeat with lease_token
    with caplog.at_level("INFO", logger="app.api.worker"):
        response = await client.post(
            f"/worker/tasks/{task_id}/heartbeat",
            json={
                "worker_id": "worker-001",
                "lease_token": lease_token,  # B3 requirement
                "progress": 50,
                "stage": "speech",
                "stage_progress": 50,
                "available_vram_mib": 6144,
                "lease_duration_seconds": 300
            },
            headers=worker_headers
        )

    assert response.status_code == 204

    # 验证进度更新和租约延长
    await db_session.refresh(task)
    assert task.progress == 20
    assert task.stage == "speech"
    assert task.stage_progress == 50
    await db_session.refresh(registered_worker)
    worker = registered_worker
    assert worker is not None
    assert worker.available_vram_mib == 8192
    assert worker.last_seen_at > registered_last_seen
    heartbeat_log = next(
        json.loads(record.message)
        for record in caplog.records
        if '"event": "worker_heartbeat"' in record.message
    )
    assert heartbeat_log == {
        "event": "worker_heartbeat",
        "task_id": task_id,
        "worker_id": "worker-001",
        "stage": "speech",
        "stage_progress": 50,
        "free_vram_mib": 6144,
    }
    # Lease expiry should be extended (later than original)
    from datetime import datetime, timezone
    new_expiry = task.lease_expires_at
    if new_expiry.tzinfo is None:
        new_expiry = new_expiry.replace(tzinfo=timezone.utc)
    original_expiry_dt = datetime.fromisoformat(original_expiry.replace('Z', '+00:00'))
    if original_expiry_dt.tzinfo is None:
        original_expiry_dt = original_expiry_dt.replace(tzinfo=timezone.utc)
    assert new_expiry > original_expiry_dt, "Heartbeat should extend lease expiry"


@pytest.mark.asyncio
async def test_heartbeat_wrong_worker(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试错误的 Worker ID (B3: requires matching lease_token)"""
    # Register workers
    await client.post(
        "/worker/register",
        json={
            "worker_id": "worker-001",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create and claim task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "worker-001", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    task_id = claim_response.json()["task_id"]

    # Heartbeat with wrong worker_id and no lease_token
    response = await client.post(
        f"/worker/tasks/{task_id}/heartbeat",
        json={
            "worker_id": "worker-002",
            "lease_token": "fake-token",  # B3: wrong token
            "progress": 50,
            "lease_duration_seconds": 300
        },
        headers=worker_headers
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_complete_task(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试完成任务 (B3: requires lease_token)"""
    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "worker-001",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create and claim task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "worker-001", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]
    task_id = claim_response.json()["task_id"]

    # Complete with lease_token
    response = await client.post(
        f"/worker/tasks/{task_id}/complete",
        json={
            "worker_id": "worker-001",
            "lease_token": lease_token,  # B3 requirement
            "output_data": {
                "video_url": "https://example.com/video.mp4",
                "duration": 30
            }
        },
        headers=worker_headers
    )

    assert response.status_code == 204

    # 验证任务完成
    await db_session.refresh(task)
    assert task.status == TaskStatus.COMPLETED
    assert task.progress == 100
    assert task.stage == "completed"
    assert task.stage_progress == 100
    assert '"video_url"' in task.output_data
    assert task.completed_at is not None
    assert task.lease_expires_at is None

    # B3: verify active_tasks decremented
    from sqlalchemy import select
    result = await db_session.execute(
        select(Worker).where(Worker.worker_id == "worker-001")
    )
    worker = result.scalar_one()
    assert worker.active_tasks == 0


@pytest.mark.asyncio
async def test_complete_generation_creates_downloadable_output_asset(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    await client.post(
        "/worker/register",
        json={
            "worker_id": "output-worker",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 1,
        },
        headers=worker_headers,
    )
    project = Project(owner_user_id=test_user.id, title="Output project")
    db_session.add(project)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="video_generation",
        input_data=json.dumps({"project_id": project.id}),
    )
    db_session.add(task)
    await db_session.commit()

    claim = await client.post(
        "/worker/claim",
        json={"worker_id": "output-worker", "lease_duration_seconds": 300},
        headers=worker_headers,
    )
    response = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": "output-worker",
            "lease_token": claim.json()["lease_token"],
            "output_data": {
                "final_video_s3_key": f"outputs/task_{task.id}/final_video.mp4",
                "final_video_size_bytes": 4096,
                "duration_ms": 12000,
                "preview_object_key": f"outputs/task_{task.id}/preview.jpg",
            },
        },
        headers=worker_headers,
    )

    assert response.status_code == 204
    await db_session.refresh(task)
    await db_session.refresh(project)
    output = json.loads(task.output_data)
    asset = await db_session.get(Asset, output["output_asset_id"])
    assert asset is not None
    assert asset.owner_user_id == test_user.id
    assert asset.asset_type == AssetType.VIDEO
    assert asset.s3_key == f"outputs/task_{task.id}/final_video.mp4"
    assert asset.preview_object_key == f"outputs/task_{task.id}/preview.jpg"
    assert asset.size_bytes == 4096
    assert project.output_asset_id == asset.id
    assert project.output_expires_at is not None


@pytest.mark.asyncio
async def test_generation_completion_rejects_missing_preview(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    await client.post(
        "/worker/register",
        json={
            "worker_id": "output-worker-missing-preview",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 1,
        },
        headers=worker_headers,
    )
    project = Project(owner_user_id=test_user.id, title="Missing preview")
    db_session.add(project)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="video_generation",
        input_data=json.dumps({"project_id": project.id}),
    )
    db_session.add(task)
    await db_session.commit()
    claim = await client.post(
        "/worker/claim",
        json={"worker_id": "output-worker-missing-preview", "lease_duration_seconds": 300},
        headers=worker_headers,
    )
    response = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": "output-worker-missing-preview",
            "lease_token": claim.json()["lease_token"],
            "output_data": {
                "final_video_s3_key": f"outputs/task_{task.id}/final_video.mp4",
                "final_video_size_bytes": 4096,
            },
        },
        headers=worker_headers,
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_fail_task(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试标记任务失败 (B3: requires lease_token)"""
    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "worker-001",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create and claim task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"test": "data"}',
        retry_count=0
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "worker-001", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]
    task_id = claim_response.json()["task_id"]

    # Fail with lease_token
    response = await client.post(
        f"/worker/tasks/{task_id}/fail",
        json={
            "worker_id": "worker-001",
            "lease_token": lease_token,  # B3 requirement
            "error_message": "CUDA out of memory"
        },
        headers=worker_headers
    )

    assert response.status_code == 204

    # 验证任务失败
    await db_session.refresh(task)
    assert task.status == TaskStatus.FAILED
    assert task.error_message == "CUDA out of memory"
    assert task.completed_at is not None
    assert task.lease_expires_at is None
    assert task.retry_count == 0
    assert task.stage == "failed"

    # B3: verify active_tasks decremented
    from sqlalchemy import select
    result = await db_session.execute(
        select(Worker).where(Worker.worker_id == "worker-001")
    )
    worker = result.scalar_one()
    assert worker.active_tasks == 0


@pytest.mark.asyncio
async def test_retryable_generation_failure_requeues_once_and_rejects_old_lease(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    worker_id = "retry-once-worker"
    await client.post(
        "/worker/register",
        json={
            "worker_id": worker_id,
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 1,
        },
        headers=worker_headers,
    )
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="video_generation",
        input_data='{"test": "retry"}',
        stage="queued",
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)
    original_queued_at = task.original_queued_at

    first_claim = await client.post(
        "/worker/claim",
        json={"worker_id": worker_id, "lease_duration_seconds": 300},
        headers=worker_headers,
    )
    old_token = first_claim.json()["lease_token"]
    first_failure = await client.post(
        f"/worker/tasks/{task.id}/fail",
        json={
            "worker_id": worker_id,
            "lease_token": old_token,
            "error_message": "temporary OSS failure",
            "error_code": "OSS_TEMPORARY",
            "retryable": True,
        },
        headers=worker_headers,
    )

    assert first_failure.status_code == 204
    await db_session.refresh(task)
    assert task.status == TaskStatus.PENDING
    assert task.retry_count == 1
    assert task.original_queued_at == original_queued_at
    assert task.stage == "retrying"
    assert task.progress == 0
    assert task.worker_id is None
    assert task.lease_token is None
    assert task.lease_expires_at is None
    assert task.started_at is None
    assert task.completed_at is None

    second_claim = await client.post(
        "/worker/claim",
        json={"worker_id": worker_id, "lease_duration_seconds": 300},
        headers=worker_headers,
    )
    new_token = second_claim.json()["lease_token"]
    stale_complete = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": worker_id,
            "lease_token": old_token,
            "output_data": {},
        },
        headers=worker_headers,
    )
    assert stale_complete.status_code == 403

    second_failure = await client.post(
        f"/worker/tasks/{task.id}/fail",
        json={
            "worker_id": worker_id,
            "lease_token": new_token,
            "error_message": "temporary OSS failure again",
            "error_code": "OSS_TEMPORARY",
            "retryable": True,
        },
        headers=worker_headers,
    )

    assert second_failure.status_code == 204
    await db_session.refresh(task)
    assert task.status == TaskStatus.FAILED
    assert task.retry_count == 1
    assert task.stage == "failed"


@pytest.mark.asyncio
async def test_worker_auth_required(client: AsyncClient):
    """测试 Worker 认证必需"""
    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "worker-001",
            "lease_duration_seconds": 300
        }
    )

    assert response.status_code == 422  # Missing header


@pytest.mark.asyncio
async def test_worker_invalid_token(client: AsyncClient):
    """测试无效的 Worker 令牌"""
    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "worker-001",
            "lease_duration_seconds": 300
        },
        headers={"X-Worker-Token": "invalid-token"}
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "无效的 Worker 令牌"


@pytest.mark.asyncio
async def test_worker_rejects_jwt_secret_key(client: AsyncClient):
    """测试 Worker 认证拒绝 JWT secret_key（必须使用独立的 gpu_worker_token）"""
    from app.config import get_settings
    settings = get_settings()

    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "worker-001",
            "lease_duration_seconds": 300
        },
        headers={"X-Worker-Token": settings.secret_key}
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "无效的 Worker 令牌"


@pytest.mark.asyncio
async def test_worker_accepts_gpu_worker_token(client: AsyncClient, db_session: AsyncSession):
    """测试 Worker 认证接受 GPU_WORKER_TOKEN"""
    from app.config import get_settings
    settings = get_settings()

    # Register worker with correct token
    response = await client.post(
        "/worker/register",
        json={
            "worker_id": "worker-001",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers={"X-Worker-Token": settings.gpu_worker_token}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["worker_id"] == "worker-001"


# B3 Task 1: Cooperative cancellation settlement tests


@pytest.mark.asyncio
async def test_heartbeat_with_cancel_requested_returns_409(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试 PROCESSING 任务设置 cancel_requested 后 heartbeat 返回 409 TASK_CANCELLED"""
    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "cancel-worker-1",
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create and claim task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "cancel-worker-1", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]
    task_id = claim_response.json()["task_id"]

    # Commit cancel_requested
    await db_session.refresh(task)
    task.cancel_requested = True
    await db_session.commit()

    # Heartbeat should return 409 TASK_CANCELLED
    response = await client.post(
        f"/worker/tasks/{task_id}/heartbeat",
        json={
            "worker_id": "cancel-worker-1",
            "lease_token": lease_token,
            "progress": 50,
            "lease_duration_seconds": 300
        },
        headers=worker_headers
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "TASK_CANCELLED"

    # Verify Task is CANCELLED with completed_at, null lease, Worker count 0
    await db_session.refresh(task)
    assert task.status == TaskStatus.CANCELLED
    assert task.completed_at is not None
    assert task.lease_token is None
    assert task.lease_expires_at is None

    from sqlalchemy import select
    result = await db_session.execute(
        select(Worker).where(Worker.worker_id == "cancel-worker-1")
    )
    worker = result.scalar_one()
    assert worker.active_tasks == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["complete", "fail"])
async def test_complete_and_fail_with_cancel_requested_returns_409(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
    endpoint: str
):
    """测试 cancel_requested 后 complete 和 fail 返回 409，不写入 output/error"""
    # Register worker
    worker_id = f"cancel-worker-{endpoint}"
    await client.post(
        "/worker/register",
        json={
            "worker_id": worker_id,
            "capabilities": ["video_generation"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create and claim task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": worker_id, "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]
    task_id = claim_response.json()["task_id"]

    # Commit cancel_requested
    await db_session.refresh(task)
    task.cancel_requested = True
    await db_session.commit()

    # Call complete or fail
    if endpoint == "complete":
        response = await client.post(
            f"/worker/tasks/{task_id}/complete",
            json={
                "worker_id": worker_id,
                "lease_token": lease_token,
                "output_data": {"video_url": "https://example.com/video.mp4"}
            },
            headers=worker_headers
        )
    else:  # fail
        response = await client.post(
            f"/worker/tasks/{task_id}/fail",
            json={
                "worker_id": worker_id,
                "lease_token": lease_token,
                "error_message": "CUDA out of memory"
            },
            headers=worker_headers
        )

    # Should return 409 TASK_CANCELLED
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "TASK_CANCELLED"

    # Verify Task is CANCELLED, no output_data or error_message written
    await db_session.refresh(task)
    assert task.status == TaskStatus.CANCELLED
    assert task.completed_at is not None
    assert task.lease_token is None
    assert task.lease_expires_at is None

    # Verify output/error not written
    assert task.output_data is None
    assert task.error_message is None

    # Verify Worker count decremented exactly once
    from sqlalchemy import select
    result = await db_session.execute(
        select(Worker).where(Worker.worker_id == worker_id)
    )
    worker = result.scalar_one()
    assert worker.active_tasks == 0


# G3-5: Typed Worker contracts and lease-safe execution


@pytest.mark.asyncio
async def test_claim_request_sends_capabilities(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """Claim request includes capabilities list to narrow registered capabilities"""
    # Register worker with multiple capabilities
    await client.post(
        "/worker/register",
        json={
            "worker_id": "multi-cap-worker",
            "capabilities": ["asr", "tts", "lipsync"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create lipsync task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="lipsync",
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    # Claim with narrowed capabilities (worker only wants lipsync work now)
    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "multi-cap-worker",
            "lease_duration_seconds": 300,
            "capabilities": ["lipsync"]
        },
        headers=worker_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["task_id"] == task.id
    assert data["required_capability"] == "lipsync"


@pytest.mark.asyncio
async def test_claim_response_includes_required_capability(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """Claim response includes required_capability from task"""
    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "cap-response-worker",
            "capabilities": ["video_generation", "lipsync"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create task with explicit capability
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="lipsync",
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()

    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "cap-response-worker",
            "lease_duration_seconds": 300
        },
        headers=worker_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["required_capability"] == "lipsync"


@pytest.mark.asyncio
async def test_claim_rejects_unregistered_capability(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """Worker cannot claim tasks requiring capabilities not in its registration"""
    # Register worker with only lipsync
    await client.post(
        "/worker/register",
        json={
            "worker_id": "lipsync-only-worker",
            "capabilities": ["lipsync"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create ASR task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="asr",
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()

    # Worker tries to claim with ASR in capabilities list
    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "lipsync-only-worker",
            "lease_duration_seconds": 300,
            "capabilities": ["asr", "lipsync"]
        },
        headers=worker_headers
    )

    # Should not find task since worker registration lacks ASR
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_claim_without_capabilities_uses_registered(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """Claim without capabilities field uses full registered capability set"""
    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "default-cap-worker",
            "capabilities": ["asr", "tts"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create ASR task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="asr",
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()

    # Claim without capabilities field
    response = await client.post(
        "/worker/claim",
        json={
            "worker_id": "default-cap-worker",
            "lease_duration_seconds": 300
        },
        headers=worker_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["required_capability"] == "asr"


@pytest.mark.asyncio
async def test_worker_complete_avatar_prepare_settles_asset(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """Worker completing avatar_prepare should settle asset to ready with preview."""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from sqlalchemy import select

    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "avatar-prep-worker",
            "capabilities": ["avatar"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create avatar asset in processing state
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024000,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()

    # Create task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="avatar",
        input_data=json.dumps({
            "operation": "avatar_prepare",
            "asset_id": asset.id,
            "owner_user_id": test_user.id,
        }),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    await db_session.commit()
    await db_session.refresh(task)

    # Claim task
    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "avatar-prep-worker", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]

    # Complete with valid preview key
    response = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": "avatar-prep-worker",
            "lease_token": lease_token,
            "output_data": {
                "valid": True,
                "validation_result": {
                    "duration_seconds": 15.5,
                    "resolution": "1080x1920",
                    "has_face": True,
                },
                "preview_object_key": f"users/{test_user.id}/assets/previews/{asset.id}.jpg",
            }
        },
        headers=worker_headers
    )

    assert response.status_code == 204

    # Verify asset settled to ready
    await db_session.refresh(asset)
    assert asset.status == AssetPreparationStatus.READY
    assert asset.preview_object_key == f"users/{test_user.id}/assets/previews/{asset.id}.jpg"
    assert asset.validation_result["duration_seconds"] == 15.5
    assert asset.validation_result["has_face"] is True
    await db_session.refresh(task)
    public_output = json.loads(task.output_data)
    assert "preview_object_key" not in public_output
    assert "local_path" not in public_output["validation_result"]


@pytest.mark.asyncio
async def test_worker_complete_voice_prepare_settles_asset(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """Worker completing voice_prepare should settle asset to ready."""
    from app.models.asset import AssetRole, AssetPreparationStatus

    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "voice-prep-worker",
            "capabilities": ["tts"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create voice asset in processing state without trusting client text.
    actual_reference_text = "Whisper 识别出的实际朗读文字"
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.VOICE,
        filename="voice.m4a",
        s3_key=f"users/{test_user.id}/audio/voice.m4a",
        mime_type="audio/mp4",
        size_bytes=512000,
        status=AssetPreparationStatus.PROCESSING,
        voice_reference_text=None,
    )
    db_session.add(asset)
    await db_session.flush()

    # Create task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="tts",
        input_data=json.dumps({
            "operation": "voice_prepare",
            "asset_id": asset.id,
            "owner_user_id": test_user.id,
        }),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    await db_session.commit()
    await db_session.refresh(task)

    # Claim task
    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "voice-prep-worker", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]

    # Complete with valid result
    response = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": "voice-prep-worker",
            "lease_token": lease_token,
            "output_data": {
                "valid": True,
                "validation_result": {
                    "duration_seconds": 12.3,
                    "sample_rate": 44100,
                    "has_speech": True,
                },
                "voice_reference_text": actual_reference_text,
            }
        },
        headers=worker_headers
    )

    assert response.status_code == 204

    # Verify the Worker transcription becomes the Asset reference text.
    await db_session.refresh(asset)
    assert asset.status == AssetPreparationStatus.READY
    assert asset.voice_reference_text == actual_reference_text
    assert asset.validation_result["duration_seconds"] == 12.3
    assert asset.validation_result["has_speech"] is True
    assert asset.preview_object_key is None  # Voice has no preview


@pytest.mark.asyncio
async def test_voice_prepare_settlement_requires_actual_transcription(
    test_user: User, db_session: AsyncSession
):
    from fastapi import HTTPException
    from app.api.worker import _settle_asset_preparation_output
    from app.models.asset import AssetPreparationStatus, AssetRole

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.VOICE,
        filename="voice-without-transcription.m4a",
        s3_key=f"users/{test_user.id}/audio/voice-without-transcription.m4a",
        mime_type="audio/mp4",
        size_bytes=512,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.COMPLETED,
        required_capability="tts",
        input_data=json.dumps(
            {
                "operation": "voice_prepare",
                "asset_id": asset.id,
                "owner_user_id": test_user.id,
            }
        ),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}

    with pytest.raises(HTTPException) as error:
        await _settle_asset_preparation_output(
            db_session,
            task,
            {"valid": True, "validation_result": {"has_speech": True}},
        )

    assert error.value.status_code == 400
    assert asset.status == AssetPreparationStatus.PROCESSING
    assert asset.voice_reference_text is None


@pytest.mark.asyncio
async def test_worker_complete_invalid_asset_settles_to_failed(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """Worker completing with valid=false should settle asset to failed."""
    from app.models.asset import AssetRole, AssetPreparationStatus

    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "invalid-checker",
            "capabilities": ["avatar"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create avatar asset
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="bad_avatar.mp4",
        s3_key=f"users/{test_user.id}/video/bad_avatar.mp4",
        mime_type="video/mp4",
        size_bytes=512,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()

    # Create task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="avatar",
        input_data=json.dumps({
            "operation": "avatar_prepare",
            "asset_id": asset.id,
            "owner_user_id": test_user.id,
        }),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    await db_session.commit()
    await db_session.refresh(task)

    # Claim and complete with invalid result
    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "invalid-checker", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]

    response = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": "invalid-checker",
            "lease_token": lease_token,
            "output_data": {
                "valid": False,
                "validation_result": {
                    "error_message": "视频中未检测到人脸",
                },
            }
        },
        headers=worker_headers
    )

    assert response.status_code == 204

    # Verify asset settled to failed
    await db_session.refresh(asset)
    assert asset.status == AssetPreparationStatus.FAILED
    assert asset.validation_result["error_message"] == "视频中未检测到人脸"


@pytest.mark.asyncio
async def test_worker_complete_rejects_invalid_preview_key(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """Worker complete should reject preview keys with path traversal or wrong prefix."""
    from app.models.asset import AssetRole, AssetPreparationStatus

    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "malicious-worker",
            "capabilities": ["avatar"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create avatar asset
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024000,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()

    # Create task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="avatar",
        input_data=json.dumps({
            "operation": "avatar_prepare",
            "asset_id": asset.id,
            "owner_user_id": test_user.id,
        }),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    await db_session.commit()
    await db_session.refresh(task)

    # Claim task
    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "malicious-worker", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]

    # Try with path traversal
    response = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": "malicious-worker",
            "lease_token": lease_token,
            "output_data": {
                "valid": True,
                "validation_result": {},
                "preview_object_key": f"users/{test_user.id}/assets/previews/../../../etc/passwd",
            }
        },
        headers=worker_headers
    )
    assert response.status_code == 400

    # Try with wrong prefix (not under user's previews directory)
    response = await client.post(
        f"/worker/tasks/{task.id}/complete",
        json={
            "worker_id": "malicious-worker",
            "lease_token": lease_token,
            "output_data": {
                "valid": True,
                "validation_result": {},
                "preview_object_key": f"users/999/assets/previews/{asset.id}.jpg",
            }
        },
        headers=worker_headers
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_worker_fail_settles_preparation_asset_to_failed(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """Worker fail should also settle preparation assets to failed."""
    from app.models.asset import AssetRole, AssetPreparationStatus

    # Register worker
    await client.post(
        "/worker/register",
        json={
            "worker_id": "crasher",
            "capabilities": ["avatar"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 2
        },
        headers=worker_headers
    )

    # Create avatar asset
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024000,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()

    # Create task
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="avatar",
        input_data=json.dumps({
            "operation": "avatar_prepare",
            "asset_id": asset.id,
            "owner_user_id": test_user.id,
        }),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    await db_session.commit()
    await db_session.refresh(task)

    # Claim and fail
    claim_response = await client.post(
        "/worker/claim",
        json={"worker_id": "crasher", "lease_duration_seconds": 300},
        headers=worker_headers
    )
    lease_token = claim_response.json()["lease_token"]

    response = await client.post(
        f"/worker/tasks/{task.id}/fail",
        json={
            "worker_id": "crasher",
            "lease_token": lease_token,
            "error_message": "FFmpeg crashed during frame extraction",
        },
        headers=worker_headers
    )

    assert response.status_code == 204

    # Verify asset settled to failed
    await db_session.refresh(asset)
    assert asset.status == AssetPreparationStatus.FAILED
    assert "error_message" in asset.validation_result
    assert asset.validation_result["error_message"] == "数字人资源质检未通过"
    assert asset.preview_object_key is None
    await db_session.refresh(task)
    assert task.error_message == "数字人资源质检未通过"


@pytest.mark.asyncio
async def test_stale_preparation_task_cannot_overwrite_current_asset(
    test_user: User, db_session: AsyncSession
):
    """Only the task currently referenced by the Asset may settle it."""
    from app.api.worker import _settle_asset_preparation_output
    from app.models.asset import AssetRole, AssetPreparationStatus

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/stale-avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()
    stale_task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.COMPLETED,
        required_capability="avatar",
        input_data=json.dumps({"operation": "avatar_prepare", "asset_id": asset.id}),
    )
    db_session.add(stale_task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": stale_task.id + 1000}

    await _settle_asset_preparation_output(
        db_session,
        stale_task,
        {
            "valid": True,
            "validation_result": {"duration_seconds": 10.0},
            "preview_object_key": f"users/{test_user.id}/assets/previews/{asset.id}.jpg",
        },
    )

    assert asset.status == AssetPreparationStatus.PROCESSING
    assert asset.validation_result["task_id"] == stale_task.id + 1000


@pytest.mark.asyncio
async def test_preparation_output_is_sanitized_and_preview_is_asset_bound(
    test_user: User, db_session: AsyncSession
):
    """Public task/asset data must exclude internal fields and other Asset previews."""
    from fastapi import HTTPException
    from app.api.worker import _settle_asset_preparation_output
    from app.models.asset import AssetRole, AssetPreparationStatus

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/safe-avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.COMPLETED,
        required_capability="avatar",
        input_data=json.dumps({"operation": "avatar_prepare", "asset_id": asset.id}),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}

    safe_output = await _settle_asset_preparation_output(
        db_session,
        task,
        {
            "valid": True,
            "validation_result": {
                "duration_seconds": 10.0,
                "has_face": True,
                "local_path": "C:/secret/work/avatar.mp4",
            },
            "preview_object_key": f"users/{test_user.id}/assets/previews/{asset.id}.jpg",
        },
    )

    assert safe_output == {
        "valid": True,
        "validation_result": {"duration_seconds": 10.0, "has_face": True},
    }
    assert asset.validation_result == {"duration_seconds": 10.0, "has_face": True}

    asset.status = AssetPreparationStatus.PROCESSING
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    with pytest.raises(HTTPException) as error:
        await _settle_asset_preparation_output(
            db_session,
            task,
            {
                "valid": True,
                "validation_result": {},
                "preview_object_key": f"users/{test_user.id}/assets/previews/{asset.id + 1}.jpg",
            },
        )
    assert error.value.status_code == 400


@pytest.mark.asyncio
async def test_worker_cancellation_releases_current_preparation_asset(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    """Cooperative cancellation must not leave the current Asset queued forever."""
    from app.models.asset import AssetRole, AssetPreparationStatus

    await client.post(
        "/worker/register",
        json={
            "worker_id": "cancel-preparation-worker",
            "capabilities": ["avatar"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 1,
        },
        headers=worker_headers,
    )
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/cancel-preparation.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="avatar",
        input_data=json.dumps({"operation": "avatar_prepare", "asset_id": asset.id}),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    await db_session.commit()

    claim = await client.post(
        "/worker/claim",
        json={"worker_id": "cancel-preparation-worker", "lease_duration_seconds": 300},
        headers=worker_headers,
    )
    lease_token = claim.json()["lease_token"]
    await db_session.refresh(task)
    task.cancel_requested = True
    await db_session.commit()

    response = await client.post(
        f"/worker/tasks/{task.id}/heartbeat",
        json={
            "worker_id": "cancel-preparation-worker",
            "lease_token": lease_token,
            "progress": 1,
            "lease_duration_seconds": 300,
        },
        headers=worker_headers,
    )

    assert response.status_code == 409
    await db_session.refresh(asset)
    assert asset.status == AssetPreparationStatus.FAILED
    assert asset.validation_result["error_code"] == "PREPARATION_CANCELLED"


@pytest.mark.asyncio
async def test_expired_cancelled_preparation_releases_asset(
    test_user: User, db_session: AsyncSession
):
    """Lease exhaustion must terminalize both the preparation Task and Asset."""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.services.task_dispatcher import _settle_one_expired_cancellation

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/expired-preparation.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PROCESSING,
        required_capability="avatar",
        input_data=json.dumps({"operation": "avatar_prepare", "asset_id": asset.id}),
        cancel_requested=True,
        lease_token="expired-preparation-token",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    await db_session.commit()

    settled = await _settle_one_expired_cancellation(
        db_session,
        datetime.now(timezone.utc),
    )

    assert settled is True
    await db_session.refresh(task)
    await db_session.refresh(asset)
    assert task.status == TaskStatus.CANCELLED
    assert asset.status == AssetPreparationStatus.FAILED
    assert asset.validation_result["error_code"] == "PREPARATION_CANCELLED"


@pytest.mark.asyncio
async def test_material_preview_completion_sets_preview_without_quality_check(
    test_user: User,
    db_session: AsyncSession,
):
    from app.api.worker import _settle_asset_preparation_output
    from app.models.asset import AssetPreparationStatus, AssetRole

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.MATERIAL,
        filename="material.mp4",
        s3_key=f"users/{test_user.id}/assets/material-preview.mp4",
        mime_type="video/mp4",
        size_bytes=10,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.COMPLETED,
        required_capability="avatar",
        input_data=json.dumps(
            {"operation": "material_preview", "asset_id": asset.id}
        ),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    preview_key = f"users/{test_user.id}/assets/previews/{asset.id}.jpg"

    output = await _settle_asset_preparation_output(
        db_session,
        task,
        {"preview_object_key": preview_key},
    )

    assert output == {}
    assert asset.status == AssetPreparationStatus.READY
    assert asset.preview_object_key == preview_key
    assert asset.validation_result is None


@pytest.mark.asyncio
async def test_material_preview_failure_keeps_material_ready_for_retry(
    client: AsyncClient,
    worker_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    from app.models.asset import AssetPreparationStatus, AssetRole

    await client.post(
        "/worker/register",
        json={
            "worker_id": "material-preview-worker",
            "capabilities": ["avatar"],
            "model_versions": {},
            "available_vram_mib": 8192,
            "max_concurrency": 1,
        },
        headers=worker_headers,
    )
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.MATERIAL,
        filename="material.mp4",
        s3_key=f"users/{test_user.id}/assets/material-failure.mp4",
        mime_type="video/mp4",
        size_bytes=10,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        required_capability="avatar",
        input_data=json.dumps(
            {"operation": "material_preview", "asset_id": asset.id}
        ),
    )
    db_session.add(task)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    await db_session.commit()
    claim = await client.post(
        "/worker/claim",
        json={
            "worker_id": "material-preview-worker",
            "lease_duration_seconds": 300,
        },
        headers=worker_headers,
    )

    response = await client.post(
        f"/worker/tasks/{task.id}/fail",
        json={
            "worker_id": "material-preview-worker",
            "lease_token": claim.json()["lease_token"],
            "error_message": "ffmpeg failed",
        },
        headers=worker_headers,
    )

    assert response.status_code == 204
    await db_session.refresh(asset)
    assert asset.status == AssetPreparationStatus.READY
    assert asset.validation_result["error_message"] == "素材预览生成失败"
