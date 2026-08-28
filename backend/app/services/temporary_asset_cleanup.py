"""Cleanup project-scoped temporary assets after tasks settle."""

import json
import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset, AssetRole, AssetType
from app.models.project import Project
from app.models.task import Task, TaskStatus
from app.services.storage import StorageService
from app.services.task_payloads import collect_asset_ids

logger = logging.getLogger(__name__)


@dataclass
class TemporaryCleanupResult:
    selected_count: int
    deleted_count: int
    failed_count: int
    skipped_active_count: int


async def cleanup_settled_task_assets(db: AsyncSession, task: Task) -> None:
    """Best-effort cleanup that must never alter a terminal task result."""
    # Failed generation tasks remain retryable from the project editor; their
    # project-scoped materials are reclaimed by the age-based maintenance job.
    if task.status is not TaskStatus.COMPLETED:
        return
    if task.required_capability != "video_generation":
        return
    try:
        project_id = json.loads(task.input_data).get("project_id")
        if type(project_id) is not int:
            return
        from app.services.storage import get_storage_service

        await cleanup_temporary_assets(
            db,
            get_storage_service(),
            project_id=project_id,
            owner_user_id=task.owner_user_id,
        )
    except Exception:
        logger.exception("Temporary asset cleanup failed for task %s", task.id)


async def cleanup_temporary_assets(
    db: AsyncSession,
    storage: StorageService,
    *,
    project_id: int | None = None,
    owner_user_id: int | None = None,
    older_than: datetime | None = None,
    batch_size: int = 100,
) -> TemporaryCleanupResult:
    """Delete a bounded batch of temporary assets not used by active tasks."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    filters: list[ColumnElement[bool]] = [
        Asset.project_id.is_not(None),
        Asset.is_temporary.is_(True),
        Asset.is_deleted.is_(False),
    ]
    if project_id is not None:
        filters.append(Asset.project_id == project_id)
    if owner_user_id is not None:
        filters.append(Asset.owner_user_id == owner_user_id)
    if older_than is not None:
        filters.append(Asset.created_at < older_than)

    try:
        assets = (
            await db.scalars(
                select(Asset)
                .where(*filters)
                .order_by(Asset.created_at, Asset.id)
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            )
        ).all()

        task_filters: list[ColumnElement[bool]] = [
            Task.status.in_((TaskStatus.PENDING, TaskStatus.PROCESSING))
        ]
        if owner_user_id is not None:
            task_filters.append(Task.owner_user_id == owner_user_id)
        active_tasks = (await db.scalars(select(Task).where(*task_filters))).all()
        active_asset_ids: set[int] = set()
        for task in active_tasks:
            active_asset_ids.update(collect_asset_ids(json.loads(task.input_data)))

        deleted_count = 0
        failed_count = 0
        skipped_active_count = 0
        for asset in assets:
            if asset.id in active_asset_ids:
                skipped_active_count += 1
                continue
            expected_prefix = f"users/{asset.owner_user_id}/assets/"
            object_keys: tuple[str, ...] | None = None
            if asset.s3_key.startswith(expected_prefix) and ".." not in asset.s3_key:
                if asset.preview_object_key is None:
                    object_keys = (asset.s3_key,)
                elif asset.preview_object_key == (
                    f"users/{asset.owner_user_id}/assets/previews/{asset.id}.jpg"
                ):
                    object_keys = (asset.s3_key, asset.preview_object_key)
            elif (
                asset.project_id is not None
                and asset.asset_role == AssetRole.SOURCE
                and asset.asset_type == AssetType.VIDEO
            ):
                remote_prefix = (
                    f"outputs/imports/users/{asset.owner_user_id}/"
                    f"projects/{asset.project_id}/tasks/"
                )
                remainder = asset.s3_key.removeprefix(remote_prefix)
                parts = remainder.split("/")
                if (
                    asset.s3_key.startswith(remote_prefix)
                    and len(parts) == 2
                    and parts[0].isdigit()
                    and int(parts[0]) > 0
                    and parts[1] == "source.mp4"
                ):
                    expected_preview = remote_prefix + parts[0] + "/preview.jpg"
                    if asset.preview_object_key == expected_preview:
                        object_keys = (asset.s3_key, expected_preview)
            if object_keys is None:
                failed_count += 1
                continue
            try:
                for key in object_keys:
                    storage.delete_object(key)
            except Exception:
                failed_count += 1
                continue
            asset.is_deleted = True
            if asset.project_id is not None:
                project = await db.get(Project, asset.project_id)
                if project is not None:
                    try:
                        config = json.loads(project.config_json)
                    except (TypeError, json.JSONDecodeError):
                        config = None
                    if (
                        isinstance(config, dict)
                        and config.get("source_video_asset_id") == asset.id
                    ):
                        config.pop("source_video_asset_id")
                        project.config_json = json.dumps(
                            config,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                        project.config_version += 1
            deleted_count += 1

        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return TemporaryCleanupResult(
        selected_count=len(assets),
        deleted_count=deleted_count,
        failed_count=failed_count,
        skipped_active_count=skipped_active_count,
    )
