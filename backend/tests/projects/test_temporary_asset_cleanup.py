"""Project-scoped temporary asset cleanup contract."""

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.models.asset import Asset, AssetType
from app.models.project import Project
from app.models.task import Task, TaskStatus, TaskType
from app.models.user import User


class FakeStorage:
    def __init__(self, *failed_keys: str):
        self.failed_keys = set(failed_keys)
        self.deleted_keys: list[str] = []

    def delete_object(self, key: str) -> None:
        if key in self.failed_keys:
            raise RuntimeError("delete failed")
        self.deleted_keys.append(key)


async def create_user(db, email: str) -> User:
    user = User(email=email, hashed_password="hashed")
    db.add(user)
    await db.flush()
    return user


async def create_project(db, owner_user_id: int, title: str = "Project") -> Project:
    project = Project(owner_user_id=owner_user_id, title=title, config_json="{}")
    db.add(project)
    await db.flush()
    return project


async def create_asset(
    db,
    project: Project,
    *,
    temporary: bool = True,
    key_suffix: str = "scene.jpg",
) -> Asset:
    asset = Asset(
        owner_user_id=project.owner_user_id,
        project_id=project.id,
        is_temporary=temporary,
        asset_type=AssetType.IMAGE,
        filename=key_suffix,
        s3_key=f"users/{project.owner_user_id}/assets/image/{project.id}-{key_suffix}",
        mime_type="image/jpeg",
        size_bytes=12,
    )
    db.add(asset)
    await db.flush()
    return asset


async def create_task(
    db,
    project: Project,
    status: TaskStatus,
    asset_ids: list[int],
) -> Task:
    task = Task(
        owner_user_id=project.owner_user_id,
        task_type=TaskType.VIDEO_GENERATION,
        status=status,
        required_capability="video_generation",
        input_data=json.dumps(
            {
                "project_id": project.id,
                "speech_segments": [
                    {"overlay_asset_id": asset_id} for asset_id in asset_ids
                ],
            }
        ),
    )
    db.add(task)
    await db.flush()
    return task


@pytest.mark.asyncio
async def test_cleanup_deletes_only_matching_project_temporary_assets(db):
    from app.services.temporary_asset_cleanup import cleanup_temporary_assets

    owner = await create_user(db, "temporary-owner@example.com")
    other = await create_user(db, "temporary-other@example.com")
    project = await create_project(db, owner.id)
    other_project = await create_project(db, owner.id, "Other project")
    foreign_project = await create_project(db, other.id, "Foreign project")
    removable = await create_asset(db, project)
    permanent = await create_asset(db, project, temporary=False, key_suffix="library.jpg")
    other_asset = await create_asset(db, other_project, key_suffix="other.jpg")
    foreign_asset = await create_asset(db, foreign_project, key_suffix="foreign.jpg")
    await db.commit()
    storage = FakeStorage()

    result = await cleanup_temporary_assets(
        db,
        storage,
        project_id=project.id,
        owner_user_id=owner.id,
    )

    assert result.selected_count == 1
    assert result.deleted_count == 1
    assert storage.deleted_keys == [removable.s3_key]
    for untouched in (permanent, other_asset, foreign_asset):
        await db.refresh(untouched)
        assert untouched.is_deleted is False


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [TaskStatus.PENDING, TaskStatus.PROCESSING])
async def test_cleanup_skips_assets_referenced_by_active_tasks(db, status):
    from app.services.temporary_asset_cleanup import cleanup_temporary_assets

    owner = await create_user(db, f"active-{status.value}@example.com")
    project = await create_project(db, owner.id)
    referenced = await create_asset(db, project)
    unreferenced = await create_asset(db, project, key_suffix="removed.jpg")
    await create_task(db, project, status, [referenced.id])
    await db.commit()
    storage = FakeStorage()

    result = await cleanup_temporary_assets(
        db,
        storage,
        project_id=project.id,
        owner_user_id=owner.id,
    )

    assert result.selected_count == 2
    assert result.skipped_active_count == 1
    assert storage.deleted_keys == [unreferenced.s3_key]
    await db.refresh(referenced)
    assert referenced.is_deleted is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status", [TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED]
)
async def test_terminal_tasks_release_temporary_assets(db, status):
    from app.services.temporary_asset_cleanup import cleanup_temporary_assets

    owner = await create_user(db, f"terminal-{status.value}@example.com")
    project = await create_project(db, owner.id)
    asset = await create_asset(db, project)
    await create_task(db, project, status, [asset.id])
    await db.commit()
    storage = FakeStorage()

    result = await cleanup_temporary_assets(
        db,
        storage,
        project_id=project.id,
        owner_user_id=owner.id,
    )

    assert result.deleted_count == 1
    assert storage.deleted_keys == [asset.s3_key]


@pytest.mark.asyncio
async def test_failed_task_settlement_keeps_temporary_assets_for_retry(db, monkeypatch):
    from app.services.temporary_asset_cleanup import cleanup_settled_task_assets

    owner = await create_user(db, "failed-retry@example.com")
    project = await create_project(db, owner.id)
    asset = await create_asset(db, project)
    task = await create_task(db, project, TaskStatus.FAILED, [asset.id])
    await db.commit()
    cleanup = AsyncMock()
    monkeypatch.setattr(
        "app.services.temporary_asset_cleanup.cleanup_temporary_assets",
        cleanup,
    )

    await cleanup_settled_task_assets(db, task)

    cleanup.assert_not_awaited()
    await db.refresh(asset)
    assert asset.is_deleted is False


@pytest.mark.asyncio
async def test_completed_asr_does_not_cleanup_temporary_source(db, monkeypatch):
    from app.services.temporary_asset_cleanup import cleanup_settled_task_assets

    owner = await create_user(db, "completed-asr-keeps-source@example.com")
    project = await create_project(db, owner.id)
    asset = await create_asset(db, project)
    task = Task(
        owner_user_id=owner.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.COMPLETED,
        required_capability="asr",
        input_data=json.dumps({"project_id": project.id}),
    )
    db.add(task)
    await db.commit()
    cleanup = AsyncMock()
    monkeypatch.setattr(
        "app.services.temporary_asset_cleanup.cleanup_temporary_assets",
        cleanup,
    )

    await cleanup_settled_task_assets(db, task)

    cleanup.assert_not_awaited()
    await db.refresh(asset)
    assert asset.is_deleted is False


@pytest.mark.asyncio
async def test_completed_video_generation_deletes_remote_source_and_preview(db):
    from app.services.temporary_asset_cleanup import cleanup_settled_task_assets
    from app.models.asset import AssetRole, AssetType

    owner = await create_user(db, "completed-generation-cleans-source@example.com")
    project = await create_project(db, owner.id)
    asset = Asset(
        owner_user_id=owner.id,
        project_id=project.id,
        is_temporary=True,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.SOURCE,
        filename="source.mp4",
        s3_key=(
            f"outputs/imports/users/{owner.id}/projects/{project.id}/"
            "tasks/42/source.mp4"
        ),
        preview_object_key=(
            f"outputs/imports/users/{owner.id}/projects/{project.id}/"
            "tasks/42/preview.jpg"
        ),
        mime_type="video/mp4",
        size_bytes=12,
    )
    db.add(asset)
    await db.flush()
    project.config_json = json.dumps({"source_video_asset_id": asset.id})
    task = await create_task(db, project, TaskStatus.COMPLETED, [asset.id])
    await db.commit()
    storage = FakeStorage()

    with patch(
        "app.services.storage.get_storage_service",
        return_value=storage,
    ):
        await cleanup_settled_task_assets(db, task)

    await db.refresh(asset)
    await db.refresh(project)
    assert storage.deleted_keys == [asset.s3_key, asset.preview_object_key]
    assert asset.is_deleted is True
    assert "source_video_asset_id" not in json.loads(project.config_json)


@pytest.mark.asyncio
async def test_storage_failure_remains_retryable(db):
    from app.services.temporary_asset_cleanup import cleanup_temporary_assets

    owner = await create_user(db, "retry-temporary@example.com")
    project = await create_project(db, owner.id)
    asset = await create_asset(db, project)
    await db.commit()

    failed = await cleanup_temporary_assets(
        db,
        FakeStorage(asset.s3_key),
        project_id=project.id,
        owner_user_id=owner.id,
    )
    await db.refresh(asset)
    assert failed.failed_count == 1
    assert asset.is_deleted is False

    storage = FakeStorage()
    retried = await cleanup_temporary_assets(
        db,
        storage,
        project_id=project.id,
        owner_user_id=owner.id,
    )
    assert retried.deleted_count == 1
    assert storage.deleted_keys == [asset.s3_key]


@pytest.mark.asyncio
async def test_cleanup_rejects_preview_key_owned_by_another_asset(db):
    from app.services.temporary_asset_cleanup import cleanup_temporary_assets

    owner = await create_user(db, "foreign-preview-key@example.com")
    project = await create_project(db, owner.id)
    asset = await create_asset(db, project)
    await db.flush()
    asset.preview_object_key = (
        f"users/{owner.id}/assets/previews/{asset.id + 1}.jpg"
    )
    await db.commit()
    storage = FakeStorage()

    result = await cleanup_temporary_assets(
        db,
        storage,
        project_id=project.id,
        owner_user_id=owner.id,
    )

    assert result.failed_count == 1
    assert storage.deleted_keys == []
    await db.refresh(asset)
    assert asset.is_deleted is False


@pytest.mark.asyncio
async def test_maintenance_age_and_batch_filters(db):
    from app.services.temporary_asset_cleanup import cleanup_temporary_assets

    now = datetime(2026, 8, 12, 12, tzinfo=timezone.utc)
    owner = await create_user(db, "aged-temporary@example.com")
    project = await create_project(db, owner.id)
    old_one = await create_asset(db, project, key_suffix="old-1.jpg")
    old_two = await create_asset(db, project, key_suffix="old-2.jpg")
    recent = await create_asset(db, project, key_suffix="recent.jpg")
    await db.flush()
    old_time = now - timedelta(hours=25)
    recent_time = now - timedelta(hours=23)
    old_one.created_at = old_time
    old_two.created_at = old_time
    recent.created_at = recent_time
    await db.commit()
    storage = FakeStorage()

    result = await cleanup_temporary_assets(
        db,
        storage,
        older_than=now - timedelta(hours=24),
        batch_size=1,
    )

    assert result.selected_count == 1
    assert result.deleted_count == 1
    await db.refresh(recent)
    assert recent.is_deleted is False


@pytest.mark.asyncio
async def test_settlement_cleanup_failure_does_not_change_terminal_task(db):
    from app.services.temporary_asset_cleanup import cleanup_settled_task_assets

    owner = await create_user(db, "best-effort@example.com")
    project = await create_project(db, owner.id)
    task = await create_task(db, project, TaskStatus.COMPLETED, [])
    await db.commit()

    with patch(
        "app.services.temporary_asset_cleanup.cleanup_temporary_assets",
        new=AsyncMock(side_effect=RuntimeError("database unavailable")),
    ):
        await cleanup_settled_task_assets(db, task)

    await db.refresh(task)
    assert task.status == TaskStatus.COMPLETED


@pytest.mark.asyncio
async def test_temporary_cleanup_maintenance_command(db):
    from app.maintenance import run_temporary_cleanup_command

    now = datetime(2026, 8, 12, 12, tzinfo=timezone.utc)
    owner = await create_user(db, "maintenance-temporary@example.com")
    project = await create_project(db, owner.id)
    asset = await create_asset(db, project)
    await db.flush()
    asset.created_at = now - timedelta(hours=25)
    await db.commit()

    result = await run_temporary_cleanup_command(
        db=db,
        storage=FakeStorage(),
        older_than_hours=24,
        batch_size=10,
        now=now,
    )

    assert result.exit_code == 0
    assert result.summary == {
        "selected": 1,
        "deleted": 1,
        "failed": 0,
        "skipped_active": 0,
    }


@pytest.mark.asyncio
async def test_pending_cancel_invokes_temporary_cleanup(client, db, auth_headers):
    owner = await create_user(db, "pending-cancel-cleanup@example.com")
    project = await create_project(db, owner.id)
    task = await create_task(db, project, TaskStatus.PENDING, [])
    await db.commit()
    cleanup = AsyncMock()

    with patch("app.api.tasks.cleanup_settled_task_assets", cleanup):
        response = await client.post(
            f"/tasks/{task.id}/cancel",
            headers=auth_headers(owner.id),
        )

    assert response.status_code == 204
    cleanup.assert_awaited_once()


@pytest.mark.asyncio
async def test_expired_cancel_invokes_temporary_cleanup(db):
    from app.services.task_dispatcher import _settle_one_expired_cancellation

    owner = await create_user(db, "expired-cancel-cleanup@example.com")
    project = await create_project(db, owner.id)
    task = await create_task(db, project, TaskStatus.PROCESSING, [])
    task.cancel_requested = True
    task.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()
    cleanup = AsyncMock()

    with patch(
        "app.services.task_dispatcher.cleanup_settled_task_assets",
        cleanup,
    ):
        settled = await _settle_one_expired_cancellation(
            db,
            datetime.now(timezone.utc),
        )

    assert settled is True
    cleanup.assert_awaited_once()
