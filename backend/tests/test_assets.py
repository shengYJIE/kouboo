"""Asset API 测试"""
import io
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from unittest.mock import patch, MagicMock

from app.models.user import User
from app.models.asset import Asset, AssetPreparationStatus, AssetRole, AssetType


@pytest.fixture
async def test_user(db_session: AsyncSession) -> User:
    """创建测试用户"""
    from app.services.password import hash_password
    user = User(email="asset@test.com", hashed_password=hash_password("password123"))
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
async def test_user2(db_session: AsyncSession) -> User:
    """创建第二个测试用户（用于跨用户隔离测试）"""
    from app.services.password import hash_password
    user = User(email="asset2@test.com", hashed_password=hash_password("password123"))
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
async def test_legacy_asset_response_has_null_library_sequence(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.IMAGE,
        asset_role=AssetRole.MATERIAL,
        filename="legacy.jpg",
        s3_key=f"users/{test_user.id}/assets/image/legacy.jpg",
        mime_type="image/jpeg",
        size_bytes=10,
    )
    db_session.add(asset)
    await db_session.commit()

    response = await client.get(f"/assets/{asset.id}", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["library_sequence"] is None


@pytest.mark.asyncio
async def test_create_asset_upload_url(client: AsyncClient, auth_headers: dict, test_user: User):
    """测试创建资源上传 URL"""
    with patch("app.api.assets.get_storage_service") as mock_storage:
        mock_service = MagicMock()
        mock_service.get_user_asset_key.return_value = f"users/{test_user.id}/assets/audio/test.mp3"
        mock_service.generate_presigned_upload_url.return_value = "https://s3.example.com/presigned-upload"
        mock_storage.return_value = mock_service

        response = await client.post(
            "/assets",
            json={
                "filename": "test.mp3",
                "asset_type": "audio",
                "mime_type": "audio/mpeg",
                "size_bytes": 1024000
            },
            headers=auth_headers
        )

        assert response.status_code == 201
        data = response.json()
        assert "asset_id" in data
        assert data["upload_url"] == "https://s3.example.com/presigned-upload"
        assert data["expires_in"] == 3600


@pytest.mark.asyncio
async def test_asset_role_distinguishes_voice_from_source_audio(
    client: AsyncClient, auth_headers: dict, test_user: User
):
    with patch("app.api.assets.get_storage_service") as mock_storage:
        mock_service = MagicMock()
        mock_service.get_user_asset_key.return_value = (
            f"users/{test_user.id}/assets/audio/voice.wav"
        )
        mock_service.generate_presigned_upload_url.return_value = "https://upload.invalid"
        mock_storage.return_value = mock_service
        created = await client.post(
            "/assets",
            json={
                "filename": "voice.wav",
                "asset_type": "audio",
                "asset_role": "voice",
                "mime_type": "audio/wav",
                "size_bytes": 2048,
            },
            headers=auth_headers,
        )

    response = await client.get(f"/assets/{created.json()['asset_id']}", headers=auth_headers)

    assert created.status_code == 201
    assert response.status_code == 200
    assert response.json()["asset_role"] == "voice"


@pytest.mark.asyncio
async def test_library_assets_receive_per_role_sequences_and_list_newest_first(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
):
    async def create(filename: str, asset_type: str, role: str) -> dict:
        created = await client.post(
            "/assets",
            json={
                "filename": filename,
                "asset_type": asset_type,
                "asset_role": role,
                "mime_type": "audio/wav" if asset_type == "audio" else (
                    "image/jpeg" if asset_type == "image" else "video/mp4"
                ),
                "size_bytes": 10,
            },
            headers=auth_headers,
        )
        assert created.status_code == 201
        detail = await client.get(
            f"/assets/{created.json()['asset_id']}", headers=auth_headers
        )
        assert detail.status_code == 200
        return detail.json()

    voice1 = await create("voice-1.wav", "audio", "voice")
    voice2 = await create("voice-2.wav", "audio", "voice")
    avatar = await create("avatar-1.mp4", "video", "avatar")
    material = await create("material-1.jpg", "image", "material")
    source = await create("source.wav", "audio", "source")
    output = await create("output.mp4", "video", "output")

    assert [voice1["library_sequence"], voice2["library_sequence"]] == [1, 2]
    assert avatar["library_sequence"] == 1
    assert material["library_sequence"] == 1
    assert source["library_sequence"] is None
    assert output["library_sequence"] is None

    response = await client.get("/assets", headers=auth_headers)

    assert response.status_code == 200
    assert [item["filename"] for item in response.json()] == [
        "material-1.jpg",
        "avatar-1.mp4",
        "voice-2.wav",
        "voice-1.wav",
    ]
    assert {item["asset_role"] for item in response.json()} == {
        "voice",
        "avatar",
        "material",
    }


@pytest.mark.asyncio
async def test_library_sequences_are_independent_per_user(
    client: AsyncClient,
    auth_headers: dict,
    auth_headers2: dict,
):
    payload = {
        "filename": "voice.wav",
        "asset_type": "audio",
        "asset_role": "voice",
        "mime_type": "audio/wav",
        "size_bytes": 10,
    }
    first = await client.post("/assets", json=payload, headers=auth_headers)
    second = await client.post("/assets", json=payload, headers=auth_headers2)

    first_detail = await client.get(
        f"/assets/{first.json()['asset_id']}", headers=auth_headers
    )
    second_detail = await client.get(
        f"/assets/{second.json()['asset_id']}", headers=auth_headers2
    )

    assert first_detail.json()["library_sequence"] == 1
    assert second_detail.json()["library_sequence"] == 1


@pytest.mark.asyncio
async def test_asset_role_rejects_audio_avatar(client: AsyncClient, auth_headers: dict):
    response = await client.post(
        "/assets",
        json={
            "filename": "wrong.wav",
            "asset_type": "audio",
            "asset_role": "avatar",
            "mime_type": "audio/wav",
            "size_bytes": 2048,
        },
        headers=auth_headers,
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_create_asset_invalid_filename(client: AsyncClient, auth_headers: dict):
    """测试路径遍历防护"""
    response = await client.post(
        "/assets",
        json={
            "filename": "../../../etc/passwd",
            "asset_type": "audio",
            "mime_type": "audio/mpeg",
            "size_bytes": 1024000
        },
        headers=auth_headers
    )

    assert response.status_code == 422
    assert "路径分隔符" in response.json()["detail"][0]["msg"]


@pytest.mark.asyncio
async def test_get_asset(client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession):
    """测试获取资源信息"""
    # 创建测试资源
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        filename="test.mp3",
        s3_key=f"users/{test_user.id}/assets/audio/uuid_test.mp3",
        mime_type="audio/mpeg",
        size_bytes=1024000
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    response = await client.get(f"/assets/{asset.id}", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == asset.id
    assert data["filename"] == "test.mp3"
    assert data["owner_user_id"] == test_user.id


@pytest.mark.asyncio
async def test_get_asset_cross_user_isolation(
    client: AsyncClient,
    auth_headers: dict,
    auth_headers2: dict,
    test_user: User,
    test_user2: User,
    db_session: AsyncSession
):
    """测试跨用户隔离（用户 2 无法访问用户 1 的资源）"""
    # 用户 1 创建资源
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        filename="test.mp3",
        s3_key=f"users/{test_user.id}/assets/audio/uuid_test.mp3",
        mime_type="audio/mpeg",
        size_bytes=1024000
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    # 用户 2 尝试访问用户 1 的资源
    response = await client.get(f"/assets/{asset.id}", headers=auth_headers2)

    assert response.status_code == 404
    assert response.json()["detail"] == "资源不存在"


@pytest.mark.asyncio
async def test_get_asset_not_found(client: AsyncClient, auth_headers: dict):
    """测试获取不存在的资源"""
    response = await client.get("/assets/999999", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["detail"] == "资源不存在"


@pytest.mark.asyncio
async def test_get_asset_download_url(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试生成下载 URL"""
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.IMAGE,
        filename="test.png",
        s3_key=f"users/{test_user.id}/assets/image/uuid_test.png",
        mime_type="image/png",
        size_bytes=204800
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    with patch("app.api.assets.get_storage_service") as mock_storage:
        mock_service = MagicMock()
        mock_service.generate_presigned_download_url.return_value = "https://s3.example.com/presigned-download"
        mock_storage.return_value = mock_service

        response = await client.get(f"/assets/{asset.id}/download", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["download_url"] == "https://s3.example.com/presigned-download"
        assert data["expires_in"] == 3600


@pytest.mark.asyncio
async def test_streams_asset_content_through_authenticated_api(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        filename="result.mp4",
        s3_key=f"users/{test_user.id}/outputs/result.mp4",
        mime_type="video/mp4",
        size_bytes=3,
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    with patch("app.api.assets.get_storage_service") as mock_storage:
        mock_service = MagicMock()
        mock_service.get_object.return_value = {
            "Body": io.BytesIO(b"mp4"),
            "ContentType": "video/mp4",
            "ContentLength": 3,
        }
        mock_storage.return_value = mock_service

        response = await client.get(
            f"/assets/{asset.id}/content", headers=auth_headers
        )

    assert response.status_code == 200
    assert response.content == b"mp4"
    assert response.headers["content-type"] == "video/mp4"
    mock_service.get_object.assert_called_once_with(asset.s3_key)


@pytest.mark.asyncio
async def test_delete_asset(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试软删除资源"""
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        filename="test.mp4",
        s3_key=f"users/{test_user.id}/assets/video/uuid_test.mp4",
        mime_type="video/mp4",
        size_bytes=5120000
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    response = await client.delete(f"/assets/{asset.id}", headers=auth_headers)

    assert response.status_code == 204

    # 验证软删除
    await db_session.refresh(asset)
    assert asset.is_deleted is True

    # 验证删除后无法获取
    response = await client.get(f"/assets/{asset.id}", headers=auth_headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_delete_asset_cross_user_isolation(
    client: AsyncClient,
    auth_headers2: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试跨用户删除隔离（用户 2 无法删除用户 1 的资源）"""
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        filename="test.mp3",
        s3_key=f"users/{test_user.id}/assets/audio/uuid_test.mp3",
        mime_type="audio/mpeg",
        size_bytes=1024000
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    # 用户 2 尝试删除用户 1 的资源
    response = await client.delete(f"/assets/{asset.id}", headers=auth_headers2)

    assert response.status_code == 404

    # 验证资源未被删除
    await db_session.refresh(asset)
    assert asset.is_deleted is False


@pytest.mark.asyncio
async def test_create_asset_without_auth(client: AsyncClient):
    """测试未认证访问"""
    response = await client.post(
        "/assets",
        json={
            "filename": "test.mp3",
            "asset_type": "audio",
            "mime_type": "audio/mpeg",
            "size_bytes": 1024000
        }
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_avatar_voice_assets_start_processing(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """Avatar and voice assets should start in processing status with uploading phase."""
    from app.models.asset import AssetRole, AssetPreparationStatus

    # Create avatar asset
    response = await client.post(
        "/assets",
        json={
            "filename": "avatar.mp4",
            "asset_type": "video",
            "asset_role": "avatar",
            "mime_type": "video/mp4",
            "size_bytes": 1024000
        },
        headers=auth_headers
    )
    assert response.status_code == 201
    avatar_id = response.json()["asset_id"]

    # Verify status
    get_response = await client.get(f"/assets/{avatar_id}", headers=auth_headers)
    assert get_response.status_code == 200
    data = get_response.json()
    assert data["status"] == "processing"
    assert data["validation_result"] == {"phase": "uploading"}

    # Create voice asset
    response = await client.post(
        "/assets",
        json={
            "filename": "voice.m4a",
            "asset_type": "audio",
            "asset_role": "voice",
            "mime_type": "audio/mp4",
            "size_bytes": 512000
        },
        headers=auth_headers
    )
    assert response.status_code == 201
    voice_id = response.json()["asset_id"]

    # Verify status
    get_response = await client.get(f"/assets/{voice_id}", headers=auth_headers)
    assert get_response.status_code == 200
    data = get_response.json()
    assert data["status"] == "processing"
    assert data["validation_result"] == {"phase": "uploading"}


@pytest.mark.asyncio
async def test_material_assets_start_ready(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """Material assets should start in ready status (legacy behavior)."""
    response = await client.post(
        "/assets",
        json={
            "filename": "material.jpg",
            "asset_type": "image",
            "asset_role": "material",
            "mime_type": "image/jpeg",
            "size_bytes": 102400
        },
        headers=auth_headers
    )
    assert response.status_code == 201
    asset_id = response.json()["asset_id"]

    get_response = await client.get(f"/assets/{asset_id}", headers=auth_headers)
    assert get_response.status_code == 200
    data = get_response.json()
    assert data["status"] == "ready"
    assert data["validation_result"] is None


@pytest.mark.asyncio
async def test_temporary_material_requires_owned_project_and_is_hidden_from_library(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    from app.models.project import Project

    project = Project(owner_user_id=test_user.id, title="Temporary media")
    db_session.add(project)
    await db_session.commit()

    missing = await client.post(
        "/assets",
        json={
            "filename": "insert.jpg",
            "asset_type": "image",
            "asset_role": "material",
            "mime_type": "image/jpeg",
            "size_bytes": 128,
            "temporary": True,
        },
        headers=auth_headers,
    )
    assert missing.status_code == 422

    created = await client.post(
        "/assets",
        json={
            "filename": "insert.jpg",
            "asset_type": "image",
            "asset_role": "material",
            "mime_type": "image/jpeg",
            "size_bytes": 128,
            "temporary": True,
            "project_id": project.id,
        },
        headers=auth_headers,
    )
    assert created.status_code == 201
    asset = await db_session.get(Asset, created.json()["asset_id"])
    assert asset.project_id == project.id
    assert asset.is_temporary is True
    assert asset.library_sequence is None

    listing = await client.get("/assets", headers=auth_headers)
    assert listing.status_code == 200
    assert all(item["id"] != asset.id for item in listing.json())

    detail = await client.get(f"/assets/{asset.id}", headers=auth_headers)
    assert detail.json()["project_id"] == project.id
    assert detail.json()["is_temporary"] is True


@pytest.mark.asyncio
async def test_prepare_avatar_asset_creates_task(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """Preparing an avatar asset should create an avatar task with operation=avatar_prepare."""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.task import Task
    from sqlalchemy import select
    import json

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
        validation_result={"phase": "uploading"},
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    # Prepare the asset
    response = await client.post(
        f"/assets/{asset.id}/prepare",
        headers=auth_headers
    )
    assert response.status_code == 202
    data = response.json()
    assert data["asset_id"] == asset.id
    assert data["status"] == "processing"
    assert "task_id" in data
    task_id = data["task_id"]

    # Verify task was created
    result = await db_session.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one()
    assert task.owner_user_id == test_user.id
    assert task.required_capability == "avatar"
    input_data = json.loads(task.input_data)
    assert input_data["operation"] == "avatar_prepare"
    assert input_data["asset_id"] == asset.id
    assert input_data["owner_user_id"] == test_user.id

    # Verify asset validation_result updated
    await db_session.refresh(asset)
    assert asset.validation_result["phase"] == "queued"
    assert asset.validation_result["task_id"] == task_id


@pytest.mark.asyncio
async def test_prepare_voice_asset_without_reference_text_dispatches_whisper(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """Voice preparation derives its reference text from Worker Whisper output."""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.task import Task
    from sqlalchemy import select
    import json

    # Create voice asset without reference text
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.VOICE,
        filename="voice.m4a",
        s3_key=f"users/{test_user.id}/audio/voice.m4a",
        mime_type="audio/mp4",
        size_bytes=512000,
        status=AssetPreparationStatus.PROCESSING,
        validation_result={"phase": "uploading"},
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    # Prepare without client reference text should succeed.
    response = await client.post(
        f"/assets/{asset.id}/prepare",
        json={},
        headers=auth_headers
    )
    assert response.status_code == 202
    data = response.json()
    task_id = data["task_id"]

    # The task payload must not treat a client prompt as transcription truth.
    result = await db_session.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one()
    assert task.required_capability == "tts"
    input_data = json.loads(task.input_data)
    assert input_data["operation"] == "voice_prepare"
    assert "voice_reference_text" not in input_data

    # The Asset remains empty until Worker settlement returns actual transcription.
    await db_session.refresh(asset)
    assert asset.voice_reference_text is None


@pytest.mark.asyncio
async def test_prepare_ready_asset_returns_without_task(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """Preparing an already-ready asset should return immediately without creating a task."""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.task import Task
    from sqlalchemy import select, func

    # Create ready avatar asset
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024000,
        status=AssetPreparationStatus.READY,
        validation_result={"valid": True},
        preview_object_key=f"users/{test_user.id}/assets/previews/avatar.jpg",
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    # Count tasks before
    task_count_before = await db_session.scalar(select(func.count(Task.id)))

    # Prepare ready asset
    response = await client.post(
        f"/assets/{asset.id}/prepare",
        headers=auth_headers
    )
    assert response.status_code == 200
    data = response.json()
    assert data["asset_id"] == asset.id
    assert data["status"] == "ready"
    assert "task_id" not in data

    # Verify no new task was created
    task_count_after = await db_session.scalar(select(func.count(Task.id)))
    assert task_count_after == task_count_before


@pytest.mark.asyncio
async def test_prepare_ready_avatar_without_preview_requeues_preview_task(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    from app.models.asset import AssetPreparationStatus, AssetRole
    from app.models.task import Task
    import json
    from sqlalchemy import select

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="legacy-avatar.mp4",
        s3_key=f"users/{test_user.id}/video/legacy-avatar.mp4",
        mime_type="video/mp4",
        size_bytes=512,
        status=AssetPreparationStatus.READY,
        validation_result={"valid": True},
        preview_object_key=None,
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    response = await client.post(f"/assets/{asset.id}/prepare", headers=auth_headers)

    assert response.status_code == 202
    assert response.json()["status"] == "processing"
    task = await db_session.scalar(select(Task).where(Task.id == response.json()["task_id"]))
    assert task is not None
    assert task.required_capability == "avatar"
    assert json.loads(task.input_data)["operation"] == "avatar_prepare"


@pytest.mark.asyncio
async def test_prepare_ready_voice_ignores_client_prompt_without_task(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """A client prompt cannot become reference truth for an already-ready voice."""
    from app.models.asset import AssetPreparationStatus, AssetRole
    from app.models.task import Task
    from sqlalchemy import func, select

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.VOICE,
        filename="legacy-ready-voice.m4a",
        s3_key=f"users/{test_user.id}/audio/legacy-ready-voice.m4a",
        mime_type="audio/mp4",
        size_bytes=512,
        status=AssetPreparationStatus.READY,
        voice_reference_text=None,
    )
    db_session.add(asset)
    await db_session.commit()
    task_count_before = await db_session.scalar(select(func.count(Task.id)))

    response = await client.post(
        f"/assets/{asset.id}/prepare",
        json={"voice_reference_text": "  Fixed spoken reference text.  "},
        headers=auth_headers,
    )

    assert response.status_code == 200
    await db_session.refresh(asset)
    assert asset.voice_reference_text is None
    task_count_after = await db_session.scalar(select(func.count(Task.id)))
    assert task_count_after == task_count_before


@pytest.mark.asyncio
async def test_prepare_queued_asset_returns_existing_task(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """Preparing an asset that's already queued should return the existing task ID."""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.task import Task, TaskStatus, TaskType
    from sqlalchemy import select, func
    import json

    # Create processing asset with queued task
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

    # Create existing task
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

    # Mark asset as queued with this task
    asset.validation_result = {"phase": "queued", "task_id": task.id}
    await db_session.commit()
    await db_session.refresh(asset)

    # Count tasks before
    task_count_before = await db_session.scalar(select(func.count(Task.id)))

    # Prepare again - should return existing task
    response = await client.post(
        f"/assets/{asset.id}/prepare",
        headers=auth_headers
    )
    assert response.status_code == 202
    data = response.json()
    assert data["asset_id"] == asset.id
    assert data["status"] == "processing"
    assert data["task_id"] == task.id

    # Verify no new task was created
    task_count_after = await db_session.scalar(select(func.count(Task.id)))
    assert task_count_after == task_count_before


@pytest.mark.asyncio
async def test_prepare_wrong_asset_role_fails(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """Preparing a material asset should fail."""
    from app.models.asset import AssetRole, AssetPreparationStatus

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.IMAGE,
        asset_role=AssetRole.MATERIAL,
        filename="image.jpg",
        s3_key=f"users/{test_user.id}/image/image.jpg",
        mime_type="image/jpeg",
        size_bytes=102400,
        status=AssetPreparationStatus.READY,
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    response = await client.post(
        f"/assets/{asset.id}/prepare",
        headers=auth_headers
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_ASSET_ROLE"


@pytest.mark.asyncio
async def test_prepare_locks_asset_row_before_idempotency_check():
    """Concurrent prepare calls must serialize on the Asset row."""
    from fastapi import HTTPException
    from types import SimpleNamespace
    from app.api.assets import prepare_asset

    class EmptyResult:
        def scalar_one_or_none(self):
            return None

    class CapturingSession:
        statement = None

        async def execute(self, statement):
            self.statement = statement
            return EmptyResult()

    db = CapturingSession()
    with pytest.raises(HTTPException) as error:
        await prepare_asset(1, None, SimpleNamespace(id=1), db)

    assert error.value.status_code == 404
    assert db.statement._for_update_arg is not None


@pytest.mark.asyncio
async def test_prepare_replaces_cancelled_queued_task(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """A terminal queued task must not leave an Asset permanently stuck."""
    import json
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.task import Task, TaskStatus, TaskType

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/retry-avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(asset)
    await db_session.flush()
    cancelled = Task(
        owner_user_id=test_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.CANCELLED,
        required_capability="avatar",
        input_data=json.dumps({"operation": "avatar_prepare", "asset_id": asset.id}),
    )
    db_session.add(cancelled)
    await db_session.flush()
    asset.validation_result = {"phase": "queued", "task_id": cancelled.id}
    await db_session.commit()

    response = await client.post(f"/assets/{asset.id}/prepare", headers=auth_headers)

    assert response.status_code == 202
    assert response.json()["task_id"] != cancelled.id


@pytest.mark.asyncio
async def test_cancel_pending_preparation_releases_asset_for_retry(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """Cancelling a queued preparation task must terminalize its Asset too."""
    import json
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.task import Task, TaskStatus, TaskType

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/cancel-avatar.mp4",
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

    response = await client.post(f"/tasks/{task.id}/cancel", headers=auth_headers)

    assert response.status_code == 204
    await db_session.refresh(asset)
    assert asset.status == AssetPreparationStatus.FAILED
    assert asset.validation_result["error_code"] == "PREPARATION_CANCELLED"


@pytest.mark.asyncio
async def test_asset_response_filters_internal_validation_fields(
    client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession
):
    """Asset responses expose product metrics, never Worker paths or traces."""
    from app.models.asset import AssetRole, AssetPreparationStatus

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key=f"users/{test_user.id}/video/private-validation.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=AssetPreparationStatus.FAILED,
        validation_result={
            "duration_seconds": 8.0,
            "local_path": "C:/secret/avatar.mp4",
            "error_message": "Traceback: internal failure",
            "suggestions": [
                "读取失败 D:\\AI-Agent-Workspaces\\kouboo\\avatar.mp4",
                "读取失败 \\\\worker-host\\jobs\\avatar.mp4",
                "检查 /workspace/jobs/task-1/input.mp4",
                "检查:/workspace/jobs/task-2/input.mp4",
                "请重新录制清晰样本",
                "建议时长 10/30 秒",
                "帮助 https://example.com/help",
            ],
        },
    )
    db_session.add(asset)
    await db_session.commit()

    response = await client.get(f"/assets/{asset.id}", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["validation_result"] == {
        "duration_seconds": 8.0,
        "suggestions": [
            "请重新录制清晰样本",
            "建议时长 10/30 秒",
            "帮助 https://example.com/help",
        ],
    }


@pytest.mark.asyncio
async def test_list_assets_includes_only_library_and_temporary_source_video(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    test_user2: User,
    db_session: AsyncSession,
):
    from app.models.project import Project

    project = Project(owner_user_id=test_user.id, title="Source project")
    foreign_project = Project(owner_user_id=test_user2.id, title="Foreign project")
    db_session.add_all((project, foreign_project))
    await db_session.flush()
    assets = [
        Asset(
            owner_user_id=owner_id,
            project_id=project_id,
            is_temporary=temporary,
            asset_type=asset_type,
            asset_role=asset_role,
            filename=filename,
            s3_key=f"users/{owner_id}/assets/{filename}",
            mime_type=mime_type,
            size_bytes=10,
        )
        for filename, owner_id, project_id, temporary, asset_type, asset_role, mime_type in (
            ("voice.wav", test_user.id, None, False, AssetType.AUDIO, AssetRole.VOICE, "audio/wav"),
            ("avatar.mp4", test_user.id, None, False, AssetType.VIDEO, AssetRole.AVATAR, "video/mp4"),
            ("material.jpg", test_user.id, None, False, AssetType.IMAGE, AssetRole.MATERIAL, "image/jpeg"),
            ("source-video.mp4", test_user.id, project.id, True, AssetType.VIDEO, AssetRole.SOURCE, "video/mp4"),
            ("source-audio.wav", test_user.id, project.id, True, AssetType.AUDIO, AssetRole.SOURCE, "audio/wav"),
            ("output.mp4", test_user.id, None, False, AssetType.VIDEO, AssetRole.OUTPUT, "video/mp4"),
            ("foreign.mp4", test_user2.id, foreign_project.id, True, AssetType.VIDEO, AssetRole.SOURCE, "video/mp4"),
        )
    ]
    db_session.add_all(assets)
    await db_session.commit()

    response = await client.get("/assets", headers=auth_headers)

    assert response.status_code == 200
    assert [item["filename"] for item in response.json()] == [
        "source-video.mp4",
        "material.jpg",
        "avatar.mp4",
        "voice.wav",
    ]


@pytest.mark.asyncio
async def test_image_thumbnail_falls_back_to_its_own_object(
    test_user: User,
    db_session: AsyncSession,
):
    from app.schemas.asset import AssetResponse

    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.IMAGE,
        asset_role=AssetRole.MATERIAL,
        filename="image.jpg",
        s3_key=f"users/{test_user.id}/assets/image.jpg",
        mime_type="image/jpeg",
        size_bytes=10,
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)
    storage = MagicMock()
    storage.generate_presigned_download_url.side_effect = (
        lambda key: f"https://storage.test/{key}"
    )

    response = AssetResponse.from_asset(asset, storage)

    assert response.thumbnail_url == (
        f"https://storage.test/users/{test_user.id}/assets/image.jpg"
    )


@pytest.mark.asyncio
async def test_prepare_material_video_queues_preview_once(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession,
):
    import json
    from sqlalchemy import func, select
    from app.models.task import Task

    missing = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.MATERIAL,
        filename="material.mp4",
        s3_key=f"users/{test_user.id}/assets/material.mp4",
        mime_type="video/mp4",
        size_bytes=10,
        status=AssetPreparationStatus.READY,
    )
    ready = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.MATERIAL,
        filename="ready.mp4",
        s3_key=f"users/{test_user.id}/assets/ready.mp4",
        mime_type="video/mp4",
        size_bytes=10,
        status=AssetPreparationStatus.READY,
        preview_object_key=f"users/{test_user.id}/assets/previews/ready.jpg",
    )
    db_session.add_all((missing, ready))
    await db_session.commit()

    queued = await client.post(f"/assets/{missing.id}/prepare", headers=auth_headers)
    assert queued.status_code == 202
    task = await db_session.get(Task, queued.json()["task_id"])
    count_before = await db_session.scalar(select(func.count(Task.id)))
    unchanged = await client.post(f"/assets/{ready.id}/prepare", headers=auth_headers)
    count_after = await db_session.scalar(select(func.count(Task.id)))

    assert task.required_capability == "avatar"
    assert json.loads(task.input_data)["operation"] == "material_preview"
    assert unchanged.status_code == 200
    assert count_after == count_before


@pytest.mark.asyncio
async def test_material_preview_backfill_is_bounded_and_idempotent(
    test_user: User,
    db_session: AsyncSession,
):
    import json
    from sqlalchemy import func, select
    from app.maintenance import run_material_preview_backfill_command
    from app.models.task import Task

    eligible = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.MATERIAL,
        filename="eligible.mp4",
        s3_key=f"users/{test_user.id}/assets/eligible.mp4",
        mime_type="video/mp4",
        size_bytes=10,
        status=AssetPreparationStatus.READY,
    )
    ineligible = (
        Asset(
            owner_user_id=test_user.id,
            asset_type=AssetType.VIDEO,
            asset_role=AssetRole.MATERIAL,
            filename="temporary.mp4",
            s3_key=f"users/{test_user.id}/assets/temporary.mp4",
            mime_type="video/mp4",
            size_bytes=10,
            is_temporary=True,
        ),
        Asset(
            owner_user_id=test_user.id,
            asset_type=AssetType.IMAGE,
            asset_role=AssetRole.MATERIAL,
            filename="image.jpg",
            s3_key=f"users/{test_user.id}/assets/image-backfill.jpg",
            mime_type="image/jpeg",
            size_bytes=10,
        ),
        Asset(
            owner_user_id=test_user.id,
            asset_type=AssetType.VIDEO,
            asset_role=AssetRole.MATERIAL,
            filename="deleted.mp4",
            s3_key=f"users/{test_user.id}/assets/deleted.mp4",
            mime_type="video/mp4",
            size_bytes=10,
            is_deleted=True,
        ),
        Asset(
            owner_user_id=test_user.id,
            asset_type=AssetType.VIDEO,
            asset_role=AssetRole.MATERIAL,
            filename="previewed.mp4",
            s3_key=f"users/{test_user.id}/assets/previewed.mp4",
            mime_type="video/mp4",
            size_bytes=10,
            preview_object_key=f"users/{test_user.id}/assets/previews/existing.jpg",
        ),
    )
    db_session.add_all((eligible, *ineligible))
    await db_session.commit()

    first = await run_material_preview_backfill_command(db=db_session, batch_size=10)
    task_count = await db_session.scalar(select(func.count(Task.id)))
    task = await db_session.scalar(select(Task))
    second = await run_material_preview_backfill_command(db=db_session, batch_size=10)

    assert first.exit_code == 0
    assert first.summary == {"selected": 1, "queued": 1, "skipped": 0, "failed": 0}
    assert task_count == 1
    assert json.loads(task.input_data)["operation"] == "material_preview"
    assert second.exit_code == 0
    assert second.summary == {"selected": 1, "queued": 0, "skipped": 1, "failed": 0}
    assert await db_session.scalar(select(func.count(Task.id))) == 1
