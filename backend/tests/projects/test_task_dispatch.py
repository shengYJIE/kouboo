import pytest
import json
import importlib
from datetime import datetime, timedelta, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.models import User, Project, Asset, Task
from app.models.asset import AssetType
from app.models.task import TaskType, TaskStatus


@pytest.fixture
async def other_user(db: AsyncSession) -> User:
    from app.services.password import hash_password
    user = User(email="other@example.com", hashed_password=hash_password("password"))
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@pytest.fixture
async def owner_project(db: AsyncSession, test_user: User) -> Project:
    project = Project(owner_user_id=test_user.id, title="Owner Project")
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


@pytest.fixture
async def owner_audio_asset(db: AsyncSession, test_user: User) -> Asset:
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        filename="audio.mp3",
        s3_key="test/audio.mp3",
        mime_type="audio/mpeg",
        size_bytes=1024,
        is_deleted=False
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return asset


@pytest.fixture
async def owner_video_asset(db: AsyncSession, test_user: User) -> Asset:
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        filename="avatar.mp4",
        s3_key="test/avatar.mp4",
        mime_type="video/mp4",
        size_bytes=2048,
        is_deleted=False
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return asset


async def task_count(db: AsyncSession) -> int:
    result = await db.execute(select(func.count()).select_from(Task))
    return result.scalar()


async def assert_dispatch_rejected(db: AsyncSession, owner_user_id: int, capability: str, payload: dict, project_id: int | None, asset_ids: tuple):
    from app.services import task_dispatcher as td_module
    TaskDispatcher = getattr(td_module, "TaskDispatcher")

    before = await task_count(db)
    dispatcher = TaskDispatcher(db=db, owner_user_id=owner_user_id)

    with pytest.raises(ValueError):
        await dispatcher.dispatch(capability=capability, payload=payload, project_id=project_id, asset_ids=asset_ids)

    await db.commit()
    assert await task_count(db) == before


@pytest.mark.parametrize("capability,service_module,service_class,method,kwargs_factory", [
    ("asr", "app.projects.transcription_service", "TranscriptionService", "transcribe_asset",
     lambda f: {"asset_id": f["audio"].id, "project_id": f["project"].id}),
    ("rewrite", "app.projects.copy_service", "CopyService", "rewrite_project",
     lambda f: {"project_id": f["project"].id, "text": "测试文案"}),
    ("tts", "app.projects.tts_service", "TTSService", "synthesize_project",
     lambda f: {"project_id": f["project"].id, "voice_asset_id": f["audio"].id}),
    ("avatar", "app.assets.avatar_service", "AvatarService", "prepare_avatar",
     lambda f: {"asset_id": f["video"].id}),
    ("lipsync", "app.projects.lipsync_service", "LipsyncService", "synthesize_project",
     lambda f: {"project_id": f["project"].id, "avatar_asset_id": f["video"].id}),
    ("render", "app.projects.lipsync_service", "LipsyncService", "render_project",
     lambda f: {"project_id": f["project"].id}),
])
async def test_service_dispatch_mapping(
    db: AsyncSession,
    test_user: User,
    owner_project: Project,
    owner_audio_asset: Asset,
    owner_video_asset: Asset,
    capability: str,
    service_module: str,
    service_class: str,
    method: str,
    kwargs_factory
):
    from app.services import task_dispatcher as td_module
    TaskDispatcher = getattr(td_module, "TaskDispatcher")

    service_mod = importlib.import_module(service_module)
    ServiceClass = getattr(service_mod, service_class)

    fixtures = {"project": owner_project, "audio": owner_audio_asset, "video": owner_video_asset}
    kwargs = kwargs_factory(fixtures)

    before = await task_count(db)

    dispatcher = TaskDispatcher(db=db, owner_user_id=test_user.id)
    service = ServiceClass(task_dispatcher=dispatcher)
    task = await getattr(service, method)(**kwargs)

    await db.commit()

    assert task.owner_user_id == test_user.id
    assert task.status == TaskStatus.PENDING
    assert task.task_type == TaskType.VIDEO_GENERATION
    assert task.required_capability == capability
    expected_payload = kwargs
    if capability == "rewrite":
        expected_payload = {
            "project_id": kwargs["project_id"],
            "sentences": [kwargs["text"]],
            "style_prompt": None,
        }
    assert json.loads(task.input_data) == expected_payload
    assert await task_count(db) == before + 1


async def test_cross_owner_project_rejection(db: AsyncSession, test_user: User, other_user: User):
    other_project = Project(owner_user_id=other_user.id, title="Other Project")
    db.add(other_project)
    await db.commit()
    await db.refresh(other_project)

    await assert_dispatch_rejected(
        db, test_user.id, "rewrite",
        {"project_id": other_project.id}, other_project.id, ()
    )


async def test_cross_owner_asset_rejection(db: AsyncSession, test_user: User, other_user: User, owner_project: Project):
    other_asset = Asset(
        owner_user_id=other_user.id,
        asset_type=AssetType.AUDIO,
        filename="other.mp3",
        s3_key="test/other.mp3",
        mime_type="audio/mpeg",
        size_bytes=768,
        is_deleted=False
    )
    db.add(other_asset)
    await db.commit()
    await db.refresh(other_asset)

    await assert_dispatch_rejected(
        db, test_user.id, "asr",
        {"asset_id": other_asset.id, "project_id": owner_project.id}, owner_project.id, (other_asset.id,)
    )


async def test_soft_deleted_asset_rejection(db: AsyncSession, test_user: User, owner_project: Project):
    deleted_asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.AUDIO,
        filename="deleted.mp3",
        s3_key="test/deleted.mp3",
        mime_type="audio/mpeg",
        size_bytes=512,
        is_deleted=True
    )
    db.add(deleted_asset)
    await db.commit()
    await db.refresh(deleted_asset)

    await assert_dispatch_rejected(
        db, test_user.id, "avatar",
        {"asset_id": deleted_asset.id}, None, (deleted_asset.id,)
    )


@pytest.mark.parametrize("missing_type,capability", [("project", "rewrite"), ("asset", "avatar")])
async def test_missing_entity_rejection(db: AsyncSession, test_user: User, missing_type: str, capability: str):
    fake_id = 999999
    if missing_type == "project":
        await assert_dispatch_rejected(db, test_user.id, capability, {"project_id": fake_id}, fake_id, ())
    else:
        await assert_dispatch_rejected(db, test_user.id, capability, {"asset_id": fake_id}, None, (fake_id,))


async def test_unsupported_capability_rejection(db: AsyncSession, test_user: User, owner_project: Project):
    await assert_dispatch_rejected(
        db, test_user.id, "quantum_computing",
        {"project_id": owner_project.id}, owner_project.id, ()
    )


async def test_video_generation_capability_is_dispatchable(
    db: AsyncSession,
    test_user: User,
    owner_project: Project,
    owner_audio_asset: Asset,
    owner_video_asset: Asset,
):
    from app.services.task_dispatcher import TaskDispatcher

    task = await TaskDispatcher(db, test_user.id).dispatch(
        capability="video_generation",
        payload={
            "project_id": owner_project.id,
            "source_audio_asset_id": owner_audio_asset.id,
            "voice_asset_id": owner_audio_asset.id,
            "avatar_asset_id": owner_video_asset.id,
        },
        project_id=owner_project.id,
        asset_ids=(owner_audio_asset.id, owner_video_asset.id),
        idempotency_key="dispatcher-generation-1",
    )

    assert task.required_capability == "video_generation"
    assert task.idempotency_key == "dispatcher-generation-1"
    assert task.stage == "queued"


async def test_generation_queue_returns_existing_idempotent_task_before_user_limit(
    db: AsyncSession,
    test_user: User,
):
    from app.services.generation_queue import enqueue_generation

    first = await enqueue_generation(
        db,
        owner_user_id=test_user.id,
        payload={"request": 1},
        idempotency_key="same-request",
    )
    await enqueue_generation(
        db,
        owner_user_id=test_user.id,
        payload={"request": 2},
    )

    repeated = await enqueue_generation(
        db,
        owner_user_id=test_user.id,
        payload={"request": 1},
        idempotency_key="same-request",
    )

    assert repeated.id == first.id
    assert await task_count(db) == 2


async def test_generation_queue_rejects_third_active_task_for_same_user(
    db: AsyncSession,
    test_user: User,
):
    from app.services.generation_queue import QueueLimitError, enqueue_generation

    await enqueue_generation(db, owner_user_id=test_user.id, payload={"request": 1})
    await enqueue_generation(db, owner_user_id=test_user.id, payload={"request": 2})

    with pytest.raises(QueueLimitError, match="USER_QUEUE_LIMIT") as exc:
        await enqueue_generation(db, owner_user_id=test_user.id, payload={"request": 3})

    assert exc.value.code == "USER_QUEUE_LIMIT"


async def test_generation_queue_rejects_twenty_first_global_active_task(
    db: AsyncSession,
):
    from app.services.generation_queue import QueueLimitError, enqueue_generation

    users = [
        User(email=f"queue-{number}@example.com", hashed_password="unused-in-test")
        for number in range(21)
    ]
    db.add_all(users)
    await db.commit()

    for number, user in enumerate(users[:20]):
        await enqueue_generation(db, owner_user_id=user.id, payload={"request": number})

    with pytest.raises(QueueLimitError, match="QUEUE_FULL") as exc:
        await enqueue_generation(db, owner_user_id=users[20].id, payload={"request": 20})

    assert exc.value.code == "QUEUE_FULL"


async def test_non_generation_tasks_do_not_consume_generation_capacity(
    db: AsyncSession,
    test_user: User,
):
    from app.services.generation_queue import enqueue_generation
    from app.services.task_dispatcher import TaskDispatcher

    dispatcher = TaskDispatcher(db, test_user.id)
    for number in range(3):
        await dispatcher.dispatch(capability="asr", payload={"request": number})

    first = await enqueue_generation(db, owner_user_id=test_user.id, payload={"request": 1})
    second = await enqueue_generation(db, owner_user_id=test_user.id, payload={"request": 2})

    assert first.stage == "queued"
    assert first.stage_progress == 0
    assert first.original_queued_at is not None
    assert second.id > first.id


async def test_generation_queue_snapshot_uses_fifo_order_and_recent_median(
    db: AsyncSession,
    test_user: User,
):
    from app.services.generation_queue import enqueue_generation, queue_snapshot

    now = datetime.now(timezone.utc)
    for number, elapsed in enumerate((60, 120, 180)):
        task = Task(
            owner_user_id=test_user.id,
            task_type=TaskType.VIDEO_GENERATION,
            status=TaskStatus.COMPLETED,
            required_capability="video_generation",
            input_data="{}",
            output_data=json.dumps({"duration_ms": 10_000 + number}),
            started_at=now - timedelta(seconds=elapsed),
            completed_at=now,
            stage="completed",
            stage_progress=100,
        )
        db.add(task)
    await db.commit()

    first = await enqueue_generation(db, owner_user_id=test_user.id, payload={"request": 1})
    second = await enqueue_generation(db, owner_user_id=test_user.id, payload={"request": 2})

    snapshot = await queue_snapshot(db, second)

    assert snapshot.queue_position == 2
    assert snapshot.ahead_count == 1
    assert snapshot.estimated_wait_seconds == 120
    assert (await queue_snapshot(db, first)).ahead_count == 0


async def test_generation_payload_includes_speech_segments(
    db: AsyncSession,
    test_user: User,
    owner_project: Project,
    owner_audio_asset: Asset,
    owner_video_asset: Asset,
):
    from app.models.asset import AssetPreparationStatus, AssetRole
    from app.projects.generation_service import GenerationService
    from app.schemas.project import ProjectGenerateRequest

    material = Asset(
        owner_user_id=test_user.id,
        project_id=owner_project.id,
        is_temporary=True,
        asset_type=AssetType.IMAGE,
        filename="insert.jpg",
        s3_key="test/insert.jpg",
        mime_type="image/jpeg",
        size_bytes=512,
        is_deleted=False,
    )
    db.add(material)
    await db.flush()
    owner_project.config_json = json.dumps(
        {
            "script": "第一句话。第二句话。",
            "subtitle": {
                "template": "yellow_bounce",
                "font_size": 72,
                "position": "底部",
                "ignored": "drop",
            },
            "cover": {"title": "Owner Project"},
            "speech_segments": [
                {
                    "id": "0",
                    "text": "第一句话。",
                    "order": 0,
                    "insert_asset_id": material.id,
                    "insert_duration_seconds": 3,
                },
                {"id": "1", "text": "第二句话。", "order": 1},
            ],
        }
    )
    owner_audio_asset.asset_role = AssetRole.VOICE
    owner_audio_asset.status = AssetPreparationStatus.READY
    owner_audio_asset.voice_reference_text = "固定参考文案"
    owner_video_asset.asset_role = AssetRole.AVATAR
    owner_video_asset.status = AssetPreparationStatus.READY
    await db.commit()

    task = await GenerationService(db, test_user.id).dispatch(
        owner_project.id,
        ProjectGenerateRequest(
            voice_asset_id=owner_audio_asset.id,
            avatar_asset_id=owner_video_asset.id,
            idempotency_key="project-generation-1",
        ),
    )

    payload = json.loads(task.input_data)
    assert task.idempotency_key == "project-generation-1"
    assert "idempotency_key" not in payload
    assert payload["speech_segments"][1]["text"] == "第二句话。"
    assert payload["speech_segments"][0]["insert_media_type"] == "image"
    assert payload["subtitle"] == {
        "enabled": True,
        "template": "yellow_bounce",
        "font_size": 72,
        "color_value": 0xFFFFFFFF,
        "position": "bottom",
    }
    assert payload["cover"]["title"] == "Owner Project"
    from app.services.task_payloads import collect_asset_ids

    assert material.id in collect_asset_ids(payload)


@pytest.mark.asyncio
async def test_dispatch_has_no_fallible_query_after_commit(
    db: AsyncSession,
    test_user: User,
    monkeypatch,
):
    from app.services.task_dispatcher import TaskDispatcher

    async def fail_refresh(*_args, **_kwargs):
        raise AssertionError("post-commit refresh must not run")

    monkeypatch.setattr(db, "refresh", fail_refresh)

    task = await TaskDispatcher(db, test_user.id).dispatch(
        capability="asr",
        payload={"language": "zh"},
    )

    assert task.id is not None
    assert task.status == TaskStatus.PENDING
