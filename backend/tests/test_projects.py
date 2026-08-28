"""项目和句子管理测试"""
from datetime import datetime, timedelta, timezone
import json
import pytest
from sqlalchemy import func, select
from app.models.user import User
from app.models.asset import Asset, AssetType
from app.models.asset import AssetRole
from app.models.project import Project
from app.models.task import Task, TaskStatus, TaskType


@pytest.fixture
async def user_alice(db_session):
    """用户 Alice"""
    user = User(
        email="alice_proj@example.com",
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
        email="bob_proj@example.com",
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
async def test_create_project(client, user_alice, alice_headers):
    """测试：创建项目"""
    project_data = {
        "title": "My First Project",
        "config_json": '{"voice": "female", "speed": 1.0}'
    }

    response = await client.post("/projects", json=project_data, headers=alice_headers)

    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "My First Project"
    assert data["owner_user_id"] == user_alice.id
    assert data["config_version"] == 1
    assert data["output_asset_id"] is None
    assert data["output_expires_at"] is None
    assert "id" in data
    assert "created_at" in data
    assert "updated_at" in data


@pytest.mark.asyncio
async def test_create_project_minimal(client, user_alice, alice_headers):
    """测试：创建最小项目（只有标题）"""
    project_data = {"title": "Minimal Project"}

    response = await client.post("/projects", json=project_data, headers=alice_headers)

    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Minimal Project"
    assert data["config_json"] == "{}"


@pytest.mark.asyncio
async def test_create_project_rejects_invalid_config(client, user_alice, alice_headers):
    response = await client.post(
        "/projects",
        json={"title": "Invalid config", "config_json": "[]"},
        headers=alice_headers,
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_create_project_accepts_owned_asset(client, user_alice, alice_headers, db_session):
    asset = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        filename="voice.wav",
        s3_key="assets/alice/voice.wav",
        mime_type="audio/wav",
        size_bytes=1024,
    )
    db_session.add(asset)
    await db_session.commit()
    await db_session.refresh(asset)

    response = await client.post(
        "/projects",
        json={"title": "Owned voice", "voice_asset_id": asset.id},
        headers=alice_headers,
    )

    assert response.status_code == 201
    assert json.loads(response.json()["config_json"])["voice_asset_id"] == asset.id


@pytest.mark.asyncio
async def test_generate_project_dispatches_one_owner_scoped_task(
    client, user_alice, alice_headers, db_session
):
    assets = []
    from app.models.asset import AssetRole
    for name, asset_type, asset_role, mime_type in (
        ("source.wav", AssetType.AUDIO, AssetRole.SOURCE, "audio/wav"),
        ("voice.wav", AssetType.AUDIO, AssetRole.VOICE, "audio/wav"),
        ("avatar.mp4", AssetType.VIDEO, AssetRole.AVATAR, "video/mp4"),
    ):
        asset = Asset(
            owner_user_id=user_alice.id,
            asset_type=asset_type,
            asset_role=asset_role,
            filename=name,
            s3_key=f"assets/alice/{name}",
            mime_type=mime_type,
            size_bytes=1024,
            voice_reference_text="这是参考声音。" if asset_role == AssetRole.VOICE else None,
        )
        db_session.add(asset)
        assets.append(asset)
    await db_session.commit()
    for asset in assets:
        await db_session.refresh(asset)

    project = await client.post(
        "/projects", json={"title": "Generate"}, headers=alice_headers
    )
    response = await client.post(
        f"/projects/{project.json()['id']}/generate",
        headers=alice_headers,
        json={
            "source_audio_asset_id": assets[0].id,
            "voice_asset_id": assets[1].id,
            "voice_reference_text": "这是参考声音。",
            "avatar_asset_id": assets[2].id,
            "style_prompt": "自然口语",
        },
    )

    assert response.status_code == 202
    body = response.json()
    assert body["required_capability"] == "video_generation"
    assert body["status"] == "pending"
    task = await db_session.get(Task, body["task_id"])
    assert task is not None
    assert task.owner_user_id == user_alice.id
    assert json.loads(task.input_data)["project_id"] == project.json()["id"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("USER_QUEUE_LIMIT", "当前账号已有 2 个未完成生成任务"),
        ("QUEUE_FULL", "生成队列已满，请稍后重试"),
    ],
)
async def test_generate_project_maps_queue_limit_to_stable_429(
    client,
    alice_headers,
    monkeypatch,
    code,
    message,
):
    from app.projects.generation_service import GenerationService
    from app.services.generation_queue import QueueLimitError

    async def reject_generation(*_args, **_kwargs):
        raise QueueLimitError(code)

    monkeypatch.setattr(GenerationService, "dispatch", reject_generation)

    response = await client.post(
        "/projects/1/generate",
        headers=alice_headers,
        json={"voice_asset_id": 1, "avatar_asset_id": 2},
    )

    assert response.status_code == 429
    assert response.json() == {"code": code, "message": message}


@pytest.mark.asyncio
async def test_generate_project_dispatches_saved_script_and_render_config(
    client, user_alice, alice_headers, db_session
):
    assets = []
    from app.models.asset import AssetRole
    for name, asset_type, asset_role, mime_type in (
        ("source.wav", AssetType.AUDIO, AssetRole.SOURCE, "audio/wav"),
        ("voice.wav", AssetType.AUDIO, AssetRole.VOICE, "audio/wav"),
        ("avatar.mp4", AssetType.VIDEO, AssetRole.AVATAR, "video/mp4"),
        ("material.mp4", AssetType.VIDEO, AssetRole.MATERIAL, "video/mp4"),
    ):
        asset = Asset(
            owner_user_id=user_alice.id,
            asset_type=asset_type,
            asset_role=asset_role,
            filename=name,
            s3_key=f"assets/alice/configured-{name}",
            mime_type=mime_type,
            size_bytes=1024,
            voice_reference_text="Reference voice text." if asset_role == AssetRole.VOICE else None,
        )
        db_session.add(asset)
        assets.append(asset)
    await db_session.commit()
    for asset in assets:
        await db_session.refresh(asset)

    config = {
        "script": "This is the confirmed script.",
        "subtitle": {"enabled": True, "font_size": 42, "position": "top"},
        "cover": {
            "title": "Configured",
            "title_font_family": "Noto Serif SC",
            "ignored": "drop",
        },
        "scenes": [
            {
                "asset_id": assets[3].id,
                "mode": "pip",
                "start_seconds": 0,
                "end_seconds": 5,
            }
        ],
    }
    project = await client.post(
        "/projects",
        json={"title": "Configured", "config_json": json.dumps(config)},
        headers=alice_headers,
    )
    response = await client.post(
        f"/projects/{project.json()['id']}/generate",
        headers=alice_headers,
        json={
            "source_audio_asset_id": assets[0].id,
            "voice_asset_id": assets[1].id,
            "voice_reference_text": "Reference voice text.",
            "avatar_asset_id": assets[2].id,
        },
    )

    assert response.status_code == 202
    task = await db_session.get(Task, response.json()["task_id"])
    payload = json.loads(task.input_data)
    assert payload["script"] == config["script"]
    assert payload["subtitle"] == {
        "enabled": True,
        "template": "simple_white",
        "font_size": 42,
        "color_value": 0xFFFFFFFF,
        "position": "top",
    }
    assert payload["cover"]["title"] == "Configured"
    assert payload["cover"]["title_font_family"] == "Noto Serif SC"
    assert "ignored" not in payload["cover"]
    assert payload["scenes"] == config["scenes"]


@pytest.mark.asyncio
async def test_generate_confirmed_script_without_source_audio(
    client, user_alice, alice_headers, db_session
):
    from app.models.asset import AssetRole

    voice = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.VOICE,
        filename="voice.wav",
        s3_key="assets/alice/script-only-voice.wav",
        mime_type="audio/wav",
        size_bytes=1024,
        voice_reference_text="Reference voice text.",
    )
    avatar = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key="assets/alice/script-only-avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
    )
    db_session.add_all([voice, avatar])
    await db_session.commit()
    await db_session.refresh(voice)
    await db_session.refresh(avatar)
    project = await client.post(
        "/projects",
        json={
            "title": "Transcript only",
            "config_json": json.dumps({"script": "Confirmed script."}),
        },
        headers=alice_headers,
    )

    response = await client.post(
        f"/projects/{project.json()['id']}/generate",
        headers=alice_headers,
        json={
            "voice_asset_id": voice.id,
            "voice_reference_text": "Reference voice text.",
            "avatar_asset_id": avatar.id,
        },
    )

    assert response.status_code == 202
    task = await db_session.get(Task, response.json()["task_id"])
    payload = json.loads(task.input_data)
    assert payload["script"] == "Confirmed script."
    assert "source_audio_asset_id" not in payload


@pytest.mark.asyncio
async def test_generate_project_rejects_legacy_fullscreen_without_asset(
    client, user_alice, alice_headers, db_session
):
    assets = []
    for name, asset_type, mime_type in (
        ("source.wav", AssetType.AUDIO, "audio/wav"),
        ("voice.wav", AssetType.AUDIO, "audio/wav"),
        ("avatar.mp4", AssetType.VIDEO, "video/mp4"),
    ):
        asset = Asset(
            owner_user_id=user_alice.id,
            asset_type=asset_type,
            filename=name,
            s3_key=f"assets/alice/legacy-{name}",
            mime_type=mime_type,
            size_bytes=1024,
        )
        db_session.add(asset)
        assets.append(asset)
    await db_session.commit()
    for asset in assets:
        await db_session.refresh(asset)

    project = await client.post(
        "/projects",
        headers=alice_headers,
        json={
            "title": "Legacy fullscreen",
            "config_json": json.dumps(
                {
                    "scenes": [
                        {
                            "mode": "fullScreen",
                            "asset_id": None,
                            "start_seconds": 0,
                            "end_seconds": 5,
                        }
                    ]
                }
            ),
        },
    )
    before = await db_session.scalar(select(func.count()).select_from(Task))

    response = await client.post(
        f"/projects/{project.json()['id']}/generate",
        headers=alice_headers,
        json={
            "source_audio_asset_id": assets[0].id,
            "voice_asset_id": assets[1].id,
            "voice_reference_text": "Reference voice text.",
            "avatar_asset_id": assets[2].id,
        },
    )

    assert response.status_code == 404
    assert await db_session.scalar(select(func.count()).select_from(Task)) == before


@pytest.mark.asyncio
async def test_generate_project_rejects_foreign_asset_without_creating_task(
    client, user_alice, user_bob, alice_headers, db_session
):
    source = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        filename="source.wav",
        s3_key="assets/alice/source-generate.wav",
        mime_type="audio/wav",
        size_bytes=1024,
    )
    voice = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        filename="voice.wav",
        s3_key="assets/alice/voice-generate.wav",
        mime_type="audio/wav",
        size_bytes=1024,
    )
    foreign_avatar = Asset(
        owner_user_id=user_bob.id,
        asset_type=AssetType.VIDEO,
        filename="avatar.mp4",
        s3_key="assets/bob/avatar-generate.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
    )
    db_session.add_all([source, voice, foreign_avatar])
    await db_session.commit()
    for asset in (source, voice, foreign_avatar):
        await db_session.refresh(asset)

    project = await client.post(
        "/projects", json={"title": "Reject foreign"}, headers=alice_headers
    )
    before = await db_session.scalar(select(func.count()).select_from(Task))
    response = await client.post(
        f"/projects/{project.json()['id']}/generate",
        headers=alice_headers,
        json={
            "source_audio_asset_id": source.id,
            "voice_asset_id": voice.id,
            "voice_reference_text": "这是参考声音。",
            "avatar_asset_id": foreign_avatar.id,
        },
    )

    assert response.status_code == 404
    assert await db_session.scalar(select(func.count()).select_from(Task)) == before


@pytest.mark.asyncio
async def test_list_projects_owner_isolated(client, user_alice, user_bob, alice_headers, bob_headers):
    """测试：列出项目（只能看到自己的）"""
    # Alice 创建 2 个项目
    await client.post("/projects", json={"title": "Alice Project 1"}, headers=alice_headers)
    await client.post("/projects", json={"title": "Alice Project 2"}, headers=alice_headers)

    # Bob 创建 1 个项目
    await client.post("/projects", json={"title": "Bob Project"}, headers=bob_headers)

    # Alice 列出项目
    response = await client.get("/projects", headers=alice_headers)
    assert response.status_code == 200
    alice_projects = response.json()
    assert len(alice_projects) == 2
    assert all(p["owner_user_id"] == user_alice.id for p in alice_projects)

    # Bob 列出项目
    response = await client.get("/projects", headers=bob_headers)
    assert response.status_code == 200
    bob_projects = response.json()
    assert len(bob_projects) == 1
    assert bob_projects[0]["owner_user_id"] == user_bob.id


@pytest.mark.asyncio
async def test_list_projects_orders_by_current_output_creation_time(
    client,
    user_alice,
    alice_headers,
    db_session,
):
    titles = ["old output", "recently edited old output", "new output", "draft"]
    responses = [
        await client.post("/projects", json={"title": title}, headers=alice_headers)
        for title in titles
    ]
    projects = [
        await db_session.get(Project, response.json()["id"]) for response in responses
    ]
    base = datetime(2026, 8, 1, tzinfo=timezone.utc)
    output_times = [base, base + timedelta(days=1), base + timedelta(days=2)]
    outputs = []
    for index, created_at in enumerate(output_times):
        asset = Asset(
            owner_user_id=user_alice.id,
            project_id=projects[index].id,
            asset_type=AssetType.VIDEO,
            asset_role=AssetRole.OUTPUT,
            filename=f"output-{index}.mp4",
            s3_key=f"outputs/project-{projects[index].id}/output-{index}.mp4",
            mime_type="video/mp4",
            size_bytes=10,
            created_at=created_at,
            updated_at=created_at,
        )
        db_session.add(asset)
        outputs.append(asset)
    await db_session.flush()
    for project, output in zip(projects, outputs):
        project.output_asset_id = output.id
    projects[1].updated_at = base + timedelta(days=30)
    await db_session.commit()

    response = await client.get("/projects", headers=alice_headers)

    assert response.status_code == 200
    assert [item["title"] for item in response.json()] == [
        "new output",
        "recently edited old output",
        "old output",
        "draft",
    ]

    regenerated = Asset(
        owner_user_id=user_alice.id,
        project_id=projects[0].id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.OUTPUT,
        filename="regenerated.mp4",
        s3_key=f"outputs/project-{projects[0].id}/regenerated.mp4",
        mime_type="video/mp4",
        size_bytes=10,
        created_at=base + timedelta(days=3),
        updated_at=base + timedelta(days=3),
    )
    db_session.add(regenerated)
    await db_session.flush()
    projects[0].output_asset_id = regenerated.id
    await db_session.commit()

    response = await client.get("/projects", headers=alice_headers)

    assert [item["title"] for item in response.json()] == [
        "old output",
        "new output",
        "recently edited old output",
        "draft",
    ]


@pytest.mark.asyncio
async def test_list_projects_includes_latest_generation_status(
    client, user_alice, alice_headers, db_session
):
    project = await client.post(
        "/projects", json={"title": "Generating"}, headers=alice_headers
    )
    task = Task(
        owner_user_id=user_alice.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PROCESSING,
        required_capability="video_generation",
        progress=63,
        input_data=json.dumps({"project_id": project.json()["id"]}),
    )
    db_session.add(task)
    await db_session.commit()

    response = await client.get("/projects", headers=alice_headers)

    assert response.status_code == 200
    body = response.json()[0]
    assert body["task_status"] == "processing"
    assert body["task_progress"] == 63


@pytest.mark.asyncio
async def test_project_list_and_detail_include_output_cover_url(
    client, user_alice, alice_headers, db_session, monkeypatch
):
    from datetime import datetime, timedelta, timezone
    from app.services.storage import StorageService
    monkeypatch.setattr(
        StorageService,
        "generate_presigned_download_url",
        lambda self, key, expires_in=3600: f"https://cdn/{key}",
    )
    project_response = await client.post("/projects", json={"title": "Covered"}, headers=alice_headers)
    project_id = project_response.json()["id"]
    asset = Asset(
        owner_user_id=user_alice.id,
        project_id=project_id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.OUTPUT,
        filename="final.mp4",
        s3_key=f"outputs/task_1/final_video.mp4",
        mime_type="video/mp4",
        size_bytes=10,
        preview_object_key="outputs/task_1/preview.jpg",
    )
    db_session.add(asset)
    await db_session.flush()
    from app.models.project import Project
    project = await db_session.get(Project, project_id)
    project.output_asset_id = asset.id
    project.output_expires_at = datetime.now(timezone.utc) + timedelta(days=1)
    await db_session.commit()

    listed = await client.get("/projects", headers=alice_headers)
    assert listed.status_code == 200
    assert listed.json()[0]["cover_url"] == "https://cdn/outputs/task_1/preview.jpg"
    detail = await client.get(f"/projects/{project_id}", headers=alice_headers)
    assert detail.status_code == 200
    assert detail.json()["cover_url"] == "https://cdn/outputs/task_1/preview.jpg"


@pytest.mark.asyncio
async def test_get_project_detail(client, user_alice, alice_headers):
    """测试：获取项目详情"""
    # 创建项目
    create_resp = await client.post(
        "/projects",
        json={"title": "Detail Test", "config_json": '{"key": "value"}'},
        headers=alice_headers
    )
    project_id = create_resp.json()["id"]

    # 获取详情
    response = await client.get(f"/projects/{project_id}", headers=alice_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == project_id
    assert data["title"] == "Detail Test"
    assert data["owner_user_id"] == user_alice.id


@pytest.mark.asyncio
async def test_get_project_cross_user_404(client, user_alice, user_bob, alice_headers, bob_headers):
    """测试：跨用户访问项目返回 404"""
    # Bob 创建项目
    create_resp = await client.post("/projects", json={"title": "Bob Secret"}, headers=bob_headers)
    bob_project_id = create_resp.json()["id"]

    # Alice 尝试访问 Bob 的项目
    response = await client.get(f"/projects/{bob_project_id}", headers=alice_headers)

    assert response.status_code == 404
    assert response.json()["detail"] == "项目不存在"


@pytest.mark.asyncio
async def test_create_sentence(client, user_alice, alice_headers):
    """测试：创建句子"""
    # 创建项目
    proj_resp = await client.post("/projects", json={"title": "Sentence Test"}, headers=alice_headers)
    project_id = proj_resp.json()["id"]

    # 创建句子
    sentence_data = {
        "text": "Hello world",
        "emotion": "happy",
        "position": 0
    }

    response = await client.post(
        f"/projects/{project_id}/sentences",
        json=sentence_data,
        headers=alice_headers
    )

    assert response.status_code == 201
    data = response.json()
    assert data["text"] == "Hello world"
    assert data["emotion"] == "happy"
    assert data["position"] == 0
    assert data["text_version"] == 1
    assert data["audio_version"] == 0
    assert data["lipsync_version"] == 0
    assert data["render_version"] == 0
    assert data["project_id"] == project_id
    assert "id" in data


@pytest.mark.asyncio
async def test_create_sentence_default_emotion(client, user_alice, alice_headers):
    """测试：创建句子（默认情绪）"""
    proj_resp = await client.post("/projects", json={"title": "Test"}, headers=alice_headers)
    project_id = proj_resp.json()["id"]

    sentence_data = {"text": "Hello", "position": 0}

    response = await client.post(
        f"/projects/{project_id}/sentences",
        json=sentence_data,
        headers=alice_headers
    )

    assert response.status_code == 201
    assert response.json()["emotion"] == "neutral"


@pytest.mark.asyncio
async def test_create_sentence_rolls_back_when_version_insert_fails(
    client, user_alice, alice_headers, db_session
):
    from sqlalchemy import event, select
    from app.models.project import Sentence, SentenceVersion

    project = await client.post(
        "/projects", json={"title": "Atomic create"}, headers=alice_headers
    )

    def fail_version_insert(*_args):
        raise RuntimeError("injected version failure")

    event.listen(SentenceVersion, "before_insert", fail_version_insert)
    try:
        with pytest.raises(RuntimeError, match="injected version failure"):
            await client.post(
                f"/projects/{project.json()['id']}/sentences",
                json={"text": "must roll back", "position": 0},
                headers=alice_headers,
            )
    finally:
        event.remove(SentenceVersion, "before_insert", fail_version_insert)

    result = await db_session.execute(
        select(Sentence).where(Sentence.text == "must roll back")
    )
    assert result.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_list_sentences_ordered(client, user_alice, alice_headers):
    """测试：列出句子（按 position 排序）"""
    proj_resp = await client.post("/projects", json={"title": "Order Test"}, headers=alice_headers)
    project_id = proj_resp.json()["id"]

    # 乱序创建句子
    await client.post(f"/projects/{project_id}/sentences", json={"text": "Third", "position": 2}, headers=alice_headers)
    await client.post(f"/projects/{project_id}/sentences", json={"text": "First", "position": 0}, headers=alice_headers)
    await client.post(f"/projects/{project_id}/sentences", json={"text": "Second", "position": 1}, headers=alice_headers)

    # 列出句子
    response = await client.get(f"/projects/{project_id}/sentences", headers=alice_headers)

    assert response.status_code == 200
    sentences = response.json()
    assert len(sentences) == 3
    assert sentences[0]["text"] == "First"
    assert sentences[1]["text"] == "Second"
    assert sentences[2]["text"] == "Third"
    assert sentences[0]["position"] == 0
    assert sentences[1]["position"] == 1
    assert sentences[2]["position"] == 2


@pytest.mark.asyncio
async def test_update_sentence_text_invalidates_versions(client, user_alice, alice_headers, db_session):
    """测试：更新句子文本会递增 text_version 并重置下游版本"""
    from sqlalchemy import select
    from app.models.project import Sentence

    # 创建项目和句子
    proj_resp = await client.post("/projects", json={"title": "Version Test"}, headers=alice_headers)
    project_id = proj_resp.json()["id"]

    sent_resp = await client.post(
        f"/projects/{project_id}/sentences",
        json={"text": "Original text", "position": 0},
        headers=alice_headers
    )
    sentence_id = sent_resp.json()["id"]

    # 模拟下游处理：手动设置 audio/lipsync/render 版本
    stmt = select(Sentence).where(Sentence.id == sentence_id)
    result = await db_session.execute(stmt)
    sentence = result.scalar_one()
    sentence.audio_version = 1
    sentence.lipsync_version = 1
    sentence.render_version = 1
    await db_session.commit()

    # 更新句子文本
    update_data = {"text": "Updated text", "emotion": "sad"}
    response = await client.patch(
        f"/projects/{project_id}/sentences/{sentence_id}",
        json=update_data,
        headers=alice_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["text"] == "Updated text"
    assert data["emotion"] == "sad"
    assert data["text_version"] == 2  # 递增
    assert data["audio_version"] == 0  # 重置
    assert data["lipsync_version"] == 0  # 重置
    assert data["render_version"] == 0  # 重置


@pytest.mark.asyncio
async def test_update_sentence_creates_version_record(client, user_alice, alice_headers, db_session):
    """测试：更新句子会创建 SentenceVersion 审计记录"""
    from sqlalchemy import select
    from app.models.project import SentenceVersion

    # 创建项目和句子
    proj_resp = await client.post("/projects", json={"title": "Audit Test"}, headers=alice_headers)
    project_id = proj_resp.json()["id"]

    sent_resp = await client.post(
        f"/projects/{project_id}/sentences",
        json={"text": "Version 1", "emotion": "neutral", "position": 0},
        headers=alice_headers
    )
    sentence_id = sent_resp.json()["id"]

    # 更新句子两次
    await client.patch(
        f"/projects/{project_id}/sentences/{sentence_id}",
        json={"text": "Version 2", "emotion": "happy"},
        headers=alice_headers
    )

    await client.patch(
        f"/projects/{project_id}/sentences/{sentence_id}",
        json={"text": "Version 3", "emotion": "sad"},
        headers=alice_headers
    )

    # 验证版本记录
    stmt = select(SentenceVersion).where(SentenceVersion.sentence_id == sentence_id).order_by(SentenceVersion.version)
    result = await db_session.execute(stmt)
    versions = result.scalars().all()

    assert len(versions) == 3
    assert versions[0].version == 1
    assert versions[0].text == "Version 1"
    assert versions[0].emotion == "neutral"

    assert versions[1].version == 2
    assert versions[1].text == "Version 2"
    assert versions[1].emotion == "happy"

    assert versions[2].version == 3
    assert versions[2].text == "Version 3"
    assert versions[2].emotion == "sad"


@pytest.mark.asyncio
async def test_get_sentence_detail(client, user_alice, alice_headers):
    """测试：获取句子详情"""
    proj_resp = await client.post("/projects", json={"title": "Test"}, headers=alice_headers)
    project_id = proj_resp.json()["id"]

    sent_resp = await client.post(
        f"/projects/{project_id}/sentences",
        json={"text": "Detail test", "position": 0},
        headers=alice_headers
    )
    sentence_id = sent_resp.json()["id"]

    response = await client.get(
        f"/projects/{project_id}/sentences/{sentence_id}",
        headers=alice_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == sentence_id
    assert data["text"] == "Detail test"


@pytest.mark.asyncio
async def test_sentence_cross_user_isolation(client, user_alice, user_bob, alice_headers, bob_headers):
    """测试：跨用户访问句子返回 404"""
    # Bob 创建项目和句子
    proj_resp = await client.post("/projects", json={"title": "Bob Project"}, headers=bob_headers)
    bob_project_id = proj_resp.json()["id"]

    sent_resp = await client.post(
        f"/projects/{bob_project_id}/sentences",
        json={"text": "Bob sentence", "position": 0},
        headers=bob_headers
    )
    bob_sentence_id = sent_resp.json()["id"]

    # Alice 尝试访问 Bob 的句子
    response = await client.get(
        f"/projects/{bob_project_id}/sentences/{bob_sentence_id}",
        headers=alice_headers
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_create_sentence_in_others_project_404(client, user_alice, user_bob, alice_headers, bob_headers):
    """测试：在他人项目中创建句子返回 404"""
    # Bob 创建项目
    proj_resp = await client.post("/projects", json={"title": "Bob Project"}, headers=bob_headers)
    bob_project_id = proj_resp.json()["id"]

    # Alice 尝试在 Bob 的项目中创建句子
    response = await client.post(
        f"/projects/{bob_project_id}/sentences",
        json={"text": "Alice trying", "position": 0},
        headers=alice_headers
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_sentence_in_others_project_404(client, user_alice, user_bob, alice_headers, bob_headers):
    """测试：更新他人项目的句子返回 404"""
    # Bob 创建项目和句子
    proj_resp = await client.post("/projects", json={"title": "Bob Project"}, headers=bob_headers)
    bob_project_id = proj_resp.json()["id"]

    sent_resp = await client.post(
        f"/projects/{bob_project_id}/sentences",
        json={"text": "Bob sentence", "position": 0},
        headers=bob_headers
    )
    bob_sentence_id = sent_resp.json()["id"]

    # Alice 尝试更新 Bob 的句子
    response = await client.patch(
        f"/projects/{bob_project_id}/sentences/{bob_sentence_id}",
        json={"text": "Alice hacking"},
        headers=alice_headers
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_unique_constraint_project_position(client, user_alice, alice_headers):
    """测试：同一项目中 position 必须唯一"""
    proj_resp = await client.post("/projects", json={"title": "Test"}, headers=alice_headers)
    project_id = proj_resp.json()["id"]

    # 创建第一个句子
    await client.post(
        f"/projects/{project_id}/sentences",
        json={"text": "First", "position": 0},
        headers=alice_headers
    )

    # 尝试创建相同 position 的句子
    response = await client.post(
        f"/projects/{project_id}/sentences",
        json={"text": "Second", "position": 0},
        headers=alice_headers
    )

    # 应该失败（数据库唯一约束）
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_update_project_config_increments_version(client, user_alice, alice_headers):
    created = await client.post(
        "/projects",
        json={"title": "Editable", "config_json": '{"schema_version": 1}'},
        headers=alice_headers,
    )
    project_id = created.json()["id"]

    response = await client.patch(
        f"/projects/{project_id}",
        json={
            "config_json": '{"schema_version": 1, "script": "新文案"}',
            "config_version": 1,
        },
        headers=alice_headers,
    )

    assert response.status_code == 200
    assert response.json()["config_version"] == 2
    assert json.loads(response.json()["config_json"])["script"] == "新文案"


@pytest.mark.asyncio
async def test_update_project_rejects_stale_config_version(client, user_alice, alice_headers):
    created = await client.post(
        "/projects", json={"title": "Conflict"}, headers=alice_headers
    )
    project_id = created.json()["id"]

    first = await client.patch(
        f"/projects/{project_id}",
        json={"title": "First", "config_version": 1},
        headers=alice_headers,
    )
    assert first.status_code == 200

    stale = await client.patch(
        f"/projects/{project_id}",
        json={"title": "Stale", "config_version": 1},
        headers=alice_headers,
    )
    assert stale.status_code == 409


@pytest.mark.asyncio
async def test_update_project_returns_404_for_missing_project(client, user_alice, alice_headers):
    response = await client.patch(
        "/projects/999999",
        json={"title": "Missing", "config_version": 1},
        headers=alice_headers,
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_project_is_owner_scoped(
    client, user_alice, user_bob, alice_headers, bob_headers
):
    created = await client.post(
        "/projects", json={"title": "Alice only"}, headers=alice_headers
    )
    project_id = created.json()["id"]

    response = await client.patch(
        f"/projects/{project_id}",
        json={"title": "Bob overwrite", "config_version": 1},
        headers=bob_headers,
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_project_rejects_foreign_config_asset(
    client, user_alice, user_bob, alice_headers, bob_headers, db_session
):
    foreign_asset = Asset(
        owner_user_id=user_bob.id,
        asset_type=AssetType.VIDEO,
        filename="bob-avatar.mp4",
        s3_key="assets/bob/update-avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
    )
    db_session.add(foreign_asset)
    await db_session.commit()
    await db_session.refresh(foreign_asset)

    created = await client.post(
        "/projects", json={"title": "Asset check"}, headers=alice_headers
    )
    project_id = created.json()["id"]

    response = await client.patch(
        f"/projects/{project_id}",
        json={
            "config_json": json.dumps({"avatar_asset_id": foreign_asset.id}),
            "config_version": 1,
        },
        headers=alice_headers,
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_generate_rejects_non_ready_avatar(client, user_alice, alice_headers, db_session):
    """Generation should reject avatar assets that are not ready."""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.project import Project

    # Create assets
    source_audio = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.SOURCE,
        filename="source.wav",
        s3_key="users/alice/audio/source.wav",
        mime_type="audio/wav",
        size_bytes=1024,
        status=AssetPreparationStatus.READY,
    )
    voice = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.VOICE,
        filename="voice.m4a",
        s3_key="users/alice/audio/voice.m4a",
        mime_type="audio/mp4",
        size_bytes=512,
        status=AssetPreparationStatus.READY,
        voice_reference_text="朗读文字",
    )
    avatar_processing = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key="users/alice/video/avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024000,
        status=AssetPreparationStatus.PROCESSING,
    )
    db_session.add_all([source_audio, voice, avatar_processing])
    await db_session.flush()

    # Create project
    project = Project(
        owner_user_id=user_alice.id,
        title="Test Project",
        config_json=json.dumps({"script": "Hello", "scenes": []}),
    )
    db_session.add(project)
    await db_session.commit()
    await db_session.refresh(project)

    # Count tasks before
    task_count_before = await db_session.scalar(select(func.count(Task.id)))

    # Try to generate with processing avatar
    response = await client.post(
        f"/projects/{project.id}/generate",
        json={
            "source_audio_asset_id": source_audio.id,
            "voice_asset_id": voice.id,
            "avatar_asset_id": avatar_processing.id,
            "voice_reference_text": "朗读文字",
        },
        headers=alice_headers
    )

    # Should return 409
    assert response.status_code == 409
    assert response.json()["code"] == "ASSET_NOT_READY"

    # Verify no task was created
    task_count_after = await db_session.scalar(select(func.count(Task.id)))
    assert task_count_after == task_count_before


@pytest.mark.asyncio
async def test_generate_succeeds_with_ready_assets(client, user_alice, alice_headers, db_session):
    """Generation should succeed when all assets are ready."""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.project import Project

    # Create all ready assets
    source_audio = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.SOURCE,
        filename="source.wav",
        s3_key="users/alice/audio/source.wav",
        mime_type="audio/wav",
        size_bytes=1024,
        status=AssetPreparationStatus.READY,
    )
    avatar = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key="users/alice/video/avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024000,
        status=AssetPreparationStatus.READY,
    )
    voice = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.VOICE,
        filename="voice.m4a",
        s3_key="users/alice/audio/voice.m4a",
        mime_type="audio/mp4",
        size_bytes=512,
        status=AssetPreparationStatus.READY,
        voice_reference_text="朗读文字",
    )
    db_session.add_all([source_audio, avatar, voice])
    await db_session.flush()

    # Create project
    project = Project(
        owner_user_id=user_alice.id,
        title="Test Project",
        config_json=json.dumps({"script": "Hello", "scenes": []}),
    )
    db_session.add(project)
    await db_session.commit()
    await db_session.refresh(project)

    # Generate with all ready assets - should succeed
    response = await client.post(
        f"/projects/{project.id}/generate",
        json={
            "source_audio_asset_id": source_audio.id,
            "voice_asset_id": voice.id,
            "avatar_asset_id": avatar.id,
        },
        headers=alice_headers
    )

    # Should create task successfully
    assert response.status_code == 202
    assert "task_id" in response.json()
    task = await db_session.get(Task, response.json()["task_id"])
    assert json.loads(task.input_data)["voice_reference_text"] == "朗读文字"


@pytest.mark.asyncio
async def test_generate_uses_request_reference_text_for_legacy_ready_voice(
    client, user_alice, alice_headers, db_session
):
    """A ready voice created before reference-text persistence can still generate."""
    from app.models.asset import AssetPreparationStatus, AssetRole
    from app.models.project import Project

    avatar = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.AVATAR,
        filename="avatar.mp4",
        s3_key="users/alice/video/avatar-legacy-voice.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=AssetPreparationStatus.READY,
    )
    voice = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.VOICE,
        filename="legacy-voice.m4a",
        s3_key="users/alice/audio/legacy-voice.m4a",
        mime_type="audio/mp4",
        size_bytes=512,
        status=AssetPreparationStatus.READY,
        voice_reference_text=None,
    )
    project = Project(
        owner_user_id=user_alice.id,
        title="Legacy voice",
        config_json=json.dumps({"script": "Hello", "scenes": []}),
    )
    db_session.add_all([avatar, voice, project])
    await db_session.commit()

    response = await client.post(
        f"/projects/{project.id}/generate",
        json={
            "voice_asset_id": voice.id,
            "voice_reference_text": "  Fixed spoken reference text.  ",
            "avatar_asset_id": avatar.id,
        },
        headers=alice_headers,
    )

    assert response.status_code == 202
    task = await db_session.get(Task, response.json()["task_id"])
    assert json.loads(task.input_data)["voice_reference_text"] == (
        "Fixed spoken reference text."
    )


@pytest.mark.asyncio
async def test_generation_rejects_ready_assets_with_wrong_roles(user_alice, db_session):
    """READY source/material media cannot bypass avatar and voice preparation."""
    from app.models.asset import AssetRole, AssetPreparationStatus
    from app.models.project import Project
    from app.projects.generation_service import GenerationService
    from app.schemas.project import ProjectGenerateRequest

    source = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.SOURCE,
        filename="source.wav",
        s3_key="users/alice/audio/role-source.wav",
        mime_type="audio/wav",
        size_bytes=1024,
        status=AssetPreparationStatus.READY,
    )
    wrong_voice = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.SOURCE,
        filename="wrong-voice.wav",
        s3_key="users/alice/audio/wrong-voice.wav",
        mime_type="audio/wav",
        size_bytes=1024,
        status=AssetPreparationStatus.READY,
    )
    wrong_avatar = Asset(
        owner_user_id=user_alice.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.MATERIAL,
        filename="wrong-avatar.mp4",
        s3_key="users/alice/video/wrong-avatar.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=AssetPreparationStatus.READY,
    )
    project = Project(
        owner_user_id=user_alice.id,
        title="Role gate",
        config_json=json.dumps({"script": "Hello", "scenes": []}),
    )
    db_session.add_all([source, wrong_voice, wrong_avatar, project])
    await db_session.commit()

    request = ProjectGenerateRequest(
        source_audio_asset_id=source.id,
        voice_asset_id=wrong_voice.id,
        voice_reference_text="朗读文字",
        avatar_asset_id=wrong_avatar.id,
    )
    with pytest.raises(ValueError, match="invalid reference"):
        await GenerationService(db_session, user_alice.id).dispatch(project.id, request)
