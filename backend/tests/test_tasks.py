"""Task API 测试 - 用户端"""
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.asset import Asset, AssetType
from app.models.task import Task, TaskStatus, TaskType
from app.schemas.project import ProjectGenerateRequest
from app.schemas.task import TaskHeartbeatRequest, TaskResponse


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
    assert response.ahead_count == 1
    assert response.estimated_wait_seconds == 240
    assert response.stage == "queued"
    assert response.queued_at == now
    assert response.max_retries == 1


def test_task_heartbeat_rejects_unknown_generation_stage():
    with pytest.raises(ValidationError):
        TaskHeartbeatRequest(
            worker_id="rtx-1",
            lease_token="lease",
            progress=10,
            stage="invented",
            stage_progress=50,
        )


def test_project_generation_accepts_bounded_idempotency_key():
    request = ProjectGenerateRequest(
        voice_asset_id=1,
        avatar_asset_id=2,
        idempotency_key="generation-request-1",
    )

    assert request.idempotency_key == "generation-request-1"
    with pytest.raises(ValidationError):
        ProjectGenerateRequest(
            voice_asset_id=1,
            avatar_asset_id=2,
            idempotency_key="x" * 256,
        )


@pytest.fixture
async def test_user(db_session: AsyncSession) -> User:
    """创建测试用户"""
    from app.services.password import hash_password
    user = User(email="task@test.com", hashed_password=hash_password("password123"))
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
async def test_user2(db_session: AsyncSession) -> User:
    """创建第二个测试用户"""
    from app.services.password import hash_password
    user = User(email="task2@test.com", hashed_password=hash_password("password123"))
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
def auth_headers(test_user: User) -> dict:
    """生成认证头"""
    from app.services.token import create_access_token
    token = create_access_token(test_user.id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers2(test_user2: User) -> dict:
    """生成第二个用户的认证头"""
    from app.services.token import create_access_token
    token = create_access_token(test_user2.id)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_create_task(client: AsyncClient, auth_headers: dict, test_user: User):
    """测试创建任务"""
    response = await client.post(
        "/tasks",
        json={
            "task_type": "video_generation",
            "input_data": {
                "script": "测试脚本",
                "voice_id": "voice_001"
            }
        },
        headers=auth_headers
    )

    assert response.status_code == 201
    data = response.json()
    assert data["owner_user_id"] == test_user.id
    assert data["task_type"] == "video_generation"
    assert data["status"] == "pending"
    assert data["progress"] == 0
    assert "script" in data["input_data"]


@pytest.mark.asyncio
async def test_create_final_generation_task_returns_live_queue_snapshot(
    client: AsyncClient,
    auth_headers: dict,
):
    first = await client.post(
        "/tasks",
        headers=auth_headers,
        json={
            "task_type": "video_generation",
            "required_capability": "video_generation",
            "idempotency_key": "public-final-1",
            "input_data": {"script": "第一条"},
        },
    )
    second = await client.post(
        "/tasks",
        headers=auth_headers,
        json={
            "task_type": "video_generation",
            "required_capability": "video_generation",
            "idempotency_key": "public-final-2",
            "input_data": {"script": "第二条"},
        },
    )

    assert first.status_code == 201
    assert first.json()["stage"] == "queued"
    assert first.json()["queue_position"] == 1
    assert first.json()["ahead_count"] == 0
    assert second.status_code == 201
    assert second.json()["queue_position"] == 2
    assert second.json()["ahead_count"] == 1

    detail = await client.get(f"/tasks/{second.json()['id']}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["queue_position"] == 2


@pytest.mark.asyncio
async def test_create_final_generation_task_maps_user_limit_to_stable_429(
    client: AsyncClient,
    auth_headers: dict,
):
    request = {
        "task_type": "video_generation",
        "required_capability": "video_generation",
        "input_data": {"script": "测试"},
    }
    assert (await client.post("/tasks", headers=auth_headers, json=request)).status_code == 201
    assert (await client.post("/tasks", headers=auth_headers, json=request)).status_code == 201

    rejected = await client.post("/tasks", headers=auth_headers, json=request)

    assert rejected.status_code == 429
    assert rejected.json() == {
        "code": "USER_QUEUE_LIMIT",
        "message": "当前账号已有 2 个未完成生成任务",
    }


@pytest.mark.asyncio
async def test_cancelled_generation_immediately_releases_user_capacity(
    client: AsyncClient,
    auth_headers: dict,
):
    request = {
        "task_type": "video_generation",
        "required_capability": "video_generation",
        "input_data": {"script": "测试"},
    }
    first = await client.post("/tasks", headers=auth_headers, json=request)
    assert first.status_code == 201
    assert (await client.post("/tasks", headers=auth_headers, json=request)).status_code == 201

    cancelled = await client.post(
        f"/tasks/{first.json()['id']}/cancel",
        headers=auth_headers,
    )
    replacement = await client.post("/tasks", headers=auth_headers, json=request)

    assert cancelled.status_code == 204
    assert replacement.status_code == 201


@pytest.mark.asyncio
async def test_public_task_rejects_remote_urls(client: AsyncClient, auth_headers: dict):
    response = await client.post(
        "/tasks",
        headers=auth_headers,
        json={
            "task_type": "video_generation",
            "required_capability": "asr",
            "input_data": {
                "audio_url": "http://169.254.169.254/latest/meta-data"
            },
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_public_task_rejects_unowned_asset_id(
    client: AsyncClient,
    auth_headers: dict,
    test_user2: User,
    db_session: AsyncSession,
):
    asset = Asset(
        owner_user_id=test_user2.id,
        asset_type=AssetType.AUDIO,
        filename="private.wav",
        s3_key="users/private.wav",
        mime_type="audio/wav",
        size_bytes=16,
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    response = await client.post(
        "/tasks",
        headers=auth_headers,
        json={
            "task_type": "video_generation",
            "required_capability": "asr",
            "input_data": {"asset_id": asset.id},
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_public_task_accepts_owned_asset_id(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        filename="owned.wav",
        s3_key="users/owned.wav",
        mime_type="audio/wav",
        size_bytes=16,
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    response = await client.post(
        "/tasks",
        headers=auth_headers,
        json={
            "task_type": "video_generation",
            "required_capability": "asr",
            "input_data": {"asset_id": asset.id},
        },
    )

    assert response.status_code == 201


@pytest.mark.asyncio
async def test_public_task_rejects_unknown_capability(
    client: AsyncClient,
    auth_headers: dict,
):
    response = await client.post(
        "/tasks",
        headers=auth_headers,
        json={
            "task_type": "video_generation",
            "required_capability": "arbitrary-code",
            "input_data": {},
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_task(client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession):
    """测试获取任务详情"""
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    response = await client.get(f"/tasks/{task.id}", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == task.id
    assert data["owner_user_id"] == test_user.id


@pytest.mark.asyncio
async def test_get_task_cross_user_isolation(
    client: AsyncClient,
    auth_headers: dict,
    auth_headers2: dict,
    test_user: User,
    test_user2: User,
    db_session: AsyncSession
):
    """测试跨用户隔离"""
    task = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"test": "data"}'
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    # 用户 2 尝试访问用户 1 的任务
    response = await client.get(f"/tasks/{task.id}", headers=auth_headers2)

    assert response.status_code == 404
    assert response.json()["detail"] == "任务不存在"


@pytest.mark.asyncio
async def test_list_tasks(client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession):
    """测试获取任务列表"""
    # 创建多个任务
    tasks_created = []
    for i in range(3):
        task = Task(
            owner_user_id=test_user.id,
            task_type=TaskType.VIDEO_GENERATION,
            status=TaskStatus.PENDING,
            input_data=f'{{"index": {i}}}'
        )
        db_session.add(task)
        tasks_created.append(task)
    await db_session.commit()

    # 刷新以获取 created_at 时间戳
    for task in tasks_created:
        await db_session.refresh(task)

    response = await client.get("/tasks", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 3
    # 验证按创建时间倒序（最后创建的在前）
    # SQLite 在同一事务中创建的记录可能有相同的 created_at
    # 所以只验证所有任务都存在
    indices = [item["input_data"] for item in data]
    assert any('"index": 0' in idx for idx in indices)
    assert any('"index": 1' in idx for idx in indices)
    assert any('"index": 2' in idx for idx in indices)


@pytest.mark.asyncio
async def test_list_tasks_with_status_filter(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试按状态过滤任务列表"""
    task1 = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data='{"test": "pending"}'
    )
    task2 = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.COMPLETED,
        input_data='{"test": "completed"}'
    )
    db_session.add_all([task1, task2])
    await db_session.commit()

    response = await client.get("/tasks?status_filter=pending", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["status"] == "pending"


@pytest.mark.asyncio
async def test_create_task_without_auth(client: AsyncClient):
    """测试未认证访问"""
    response = await client.post(
        "/tasks",
        json={
            "task_type": "video_generation",
            "input_data": {"test": "data"}
        }
    )

    assert response.status_code == 403
