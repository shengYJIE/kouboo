"""安全测试：用户资源隔离和越权访问"""
import pytest
from app.models.user import User
from app.models.asset import Asset, AssetType


@pytest.fixture
async def user_alice(db_session):
    """用户 Alice"""
    user = User(
        email="alice@example.com",
        hashed_password="$argon2id$v=19$m=65536,t=3,p=4$test"
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
async def user_bob(db_session):
    """用户 Bob"""
    user = User(
        email="bob@example.com",
        hashed_password="$argon2id$v=19$m=65536,t=3,p=4$test"
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
def alice_headers(user_alice, auth_headers):
    """Alice 的认证请求头"""
    return auth_headers(user_alice.id)


@pytest.fixture
def bob_headers(user_bob, auth_headers):
    """Bob 的认证请求头"""
    return auth_headers(user_bob.id)


@pytest.mark.asyncio
async def test_user_cannot_list_other_users_assets(client, user_alice, user_bob, db_session, alice_headers):
    """测试：用户 A 无法列出用户 B 的资源"""
    # Alice 创建资源
    alice_asset = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        filename="alice_voice.wav",
        s3_key="assets/alice/voice.wav",
        mime_type="audio/wav",
        size_bytes=1024
    )
    db_session.add(alice_asset)

    # Bob 创建资源
    bob_asset = Asset(
        owner_user_id=user_bob.id,
        asset_type=AssetType.AUDIO,
        filename="bob_voice.wav",
        s3_key="assets/bob/voice.wav",
        mime_type="audio/wav",
        size_bytes=2048
    )
    db_session.add(bob_asset)
    await db_session.commit()

    # Alice 获取资源列表
    response = await client.get("/assets", headers=alice_headers)

    # Alice 只能看到自己的资源
    assert response.status_code == 200
    assets = response.json()
    assert len(assets) == 1
    assert assets[0]["owner_user_id"] == user_alice.id

    # 确认 Bob 的资源不在列表中
    asset_ids = [a["id"] for a in assets]
    assert bob_asset.id not in asset_ids


@pytest.mark.asyncio
async def test_user_cannot_access_other_users_asset_by_id(client, user_alice, user_bob, db_session, alice_headers):
    """测试：用户 A 无法通过 ID 直接访问用户 B 的资源"""
    # Bob 创建资源
    bob_asset = Asset(
        owner_user_id=user_bob.id,
        asset_type=AssetType.VIDEO,
        filename="bob_avatar.mp4",
        s3_key="assets/bob/avatar.mp4",
        mime_type="video/mp4",
        size_bytes=10240
    )
    db_session.add(bob_asset)
    await db_session.commit()
    await db_session.refresh(bob_asset)

    # Alice 尝试访问 Bob 的资源（通过猜测 ID）
    response = await client.get(f"/assets/{bob_asset.id}", headers=alice_headers)

    # 应返回 404（而不是 403，避免信息泄露）
    assert response.status_code == 404
    assert response.json()["detail"] == "资源不存在"


@pytest.mark.asyncio
async def test_user_cannot_delete_other_users_asset(client, user_alice, user_bob, db_session, alice_headers):
    """测试：用户 A 无法删除用户 B 的资源"""
    # Bob 创建资源
    bob_asset = Asset(
        owner_user_id=user_bob.id,
        asset_type=AssetType.VIDEO,
        filename="bob_material.mp4",
        s3_key="assets/bob/material.mp4",
        mime_type="video/mp4",
        size_bytes=20480
    )
    db_session.add(bob_asset)
    await db_session.commit()
    await db_session.refresh(bob_asset)

    # Alice 尝试删除 Bob 的资源
    response = await client.delete(f"/assets/{bob_asset.id}", headers=alice_headers)

    # 应返回 404
    assert response.status_code == 404

    # 验证资源仍然存在（未被标记删除）
    await db_session.refresh(bob_asset)
    assert bob_asset.is_deleted is False


@pytest.mark.asyncio
async def test_user_cannot_get_presigned_url_for_other_users_asset(client, user_alice, user_bob, db_session, alice_headers):
    """测试：用户 A 无法获取用户 B 资源的预签名 URL"""
    # Bob 创建资源
    bob_asset = Asset(
        owner_user_id=user_bob.id,
        asset_type=AssetType.AUDIO,
        filename="bob_secret.wav",
        s3_key="assets/bob/secret.wav",
        mime_type="audio/wav",
        size_bytes=4096
    )
    db_session.add(bob_asset)
    await db_session.commit()
    await db_session.refresh(bob_asset)

    # Alice 尝试获取下载 URL
    response = await client.get(f"/assets/{bob_asset.id}/download", headers=alice_headers)

    # 应返回 404
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_sequential_id_guessing_prevention(client, user_alice, user_bob, db_session, alice_headers):
    """测试：防止通过连续 ID 猜测攻击"""
    # Alice 和 Bob 各创建 5 个资源
    alice_assets = []
    bob_assets = []

    for i in range(5):
        alice_asset = Asset(
            owner_user_id=user_alice.id,
            asset_type=AssetType.AUDIO,
            filename=f"alice_{i}.wav",
            s3_key=f"assets/alice/{i}.wav",
            mime_type="audio/wav",
            size_bytes=1024 * (i + 1)
        )
        bob_asset = Asset(
            owner_user_id=user_bob.id,
            asset_type=AssetType.AUDIO,
            filename=f"bob_{i}.wav",
            s3_key=f"assets/bob/{i}.wav",
            mime_type="audio/wav",
            size_bytes=2048 * (i + 1)
        )
        db_session.add(alice_asset)
        db_session.add(bob_asset)
        alice_assets.append(alice_asset)
        bob_assets.append(bob_asset)

    await db_session.commit()

    # Alice 尝试遍历所有可能的 ID（假设 ID 是连续的）
    min_id = min([a.id for a in alice_assets + bob_assets])
    max_id = max([a.id for a in alice_assets + bob_assets])

    accessible_count = 0
    for asset_id in range(min_id, max_id + 1):
        response = await client.get(f"/assets/{asset_id}", headers=alice_headers)
        if response.status_code == 200:
            accessible_count += 1

    # Alice 应该只能访问自己的 5 个资源
    assert accessible_count == 5


@pytest.mark.asyncio
async def test_project_resource_isolation(client, user_alice, user_bob, db_session, alice_headers):
    """测试：项目中引用的资源必须属于同一用户"""
    # Bob 创建资源
    bob_voice = Asset(
        owner_user_id=user_bob.id,
        asset_type=AssetType.AUDIO,
        filename="bob_voice.wav",
        s3_key="assets/bob/voice.wav",
        mime_type="audio/wav",
        size_bytes=8192
    )
    db_session.add(bob_voice)
    await db_session.commit()
    await db_session.refresh(bob_voice)

    # Alice 尝试在自己的项目中使用 Bob 的语音
    project_data = {
        "title": "Alice's Project",
        "script": "Hello world",
        "voice_asset_id": bob_voice.id,
        "avatar_asset_id": None,
    }

    response = await client.post("/projects", json=project_data, headers=alice_headers)

    # 应返回 400 或 404（资源不存在或无权访问）
    assert response.status_code in [400, 404]
    assert response.json()["detail"].lower() != "not found"


@pytest.mark.asyncio
async def test_task_visibility_isolation(client, user_alice, user_bob, db_session, alice_headers):
    """测试：用户只能查看自己的任务"""
    # Alice 获取任务列表
    response = await client.get("/tasks", headers=alice_headers)

    assert response.status_code == 200
    tasks = response.json()

    # 所有任务都应该属于 Alice
    for task in tasks:
        assert task["owner_user_id"] == user_alice.id


@pytest.mark.asyncio
async def test_no_information_leakage_in_error_messages(client, user_alice, db_session, alice_headers):
    """测试：错误消息不泄露敏感信息"""
    # 尝试访问不存在的资源
    response = await client.get("/assets/99999", headers=alice_headers)

    assert response.status_code == 404
    error_detail = response.json()["detail"]

    # 错误消息不应包含数据库内部信息
    assert "sql" not in error_detail.lower()
    assert "table" not in error_detail.lower()
    assert "column" not in error_detail.lower()
    assert "database" not in error_detail.lower()

    # 错误消息应该简洁通用
    assert len(error_detail) < 100


@pytest.mark.asyncio
async def test_user_cannot_prepare_other_users_asset(client, user_alice, user_bob, db_session, alice_headers):
    """测试：用户 A 无法准备用户 B 的资源"""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.task import Task
    from sqlalchemy import select, func

    # Bob 创建 avatar 资源
    bob_avatar = Asset(
        owner_user_id=user_bob.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="bob_avatar.mp4",
        s3_key="assets/bob/avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024000,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add(bob_avatar)
    await db_session.commit()
    await db_session.refresh(bob_avatar)

    # Count tasks before
    task_count_before = await db_session.scalar(select(func.count(Task.id)))

    # Alice 尝试准备 Bob 的资源
    response = await client.post(f"/assets/{bob_avatar.id}/prepare", headers=alice_headers)

    # 应返回 404（而不是 403，避免信息泄露）
    assert response.status_code == 404

    # Verify no task was created
    task_count_after = await db_session.scalar(select(func.count(Task.id)))
    assert task_count_after == task_count_before
