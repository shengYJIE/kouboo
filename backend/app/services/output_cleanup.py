"""Output cleanup service - bounded expired-output deletion"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.project import Project
from app.models.asset import Asset
from app.services.storage import StorageService


@dataclass
class CleanupResult:
    """Cleanup operation result"""
    selected_count: int
    deleted_count: int
    failed_count: int
    next_retry_count: int
    deleted_output_keys: list[str]
    failed_output_keys: list[str]


async def cleanup_expired_outputs(
    db: AsyncSession,
    storage: StorageService,
    *,
    now: datetime,
    batch_size: int,
) -> CleanupResult:
    """
    Delete expired generated outputs in bounded batches.

    Selects Projects with expired output_expires_at, no future cleanup_retry_at,
    ordered by (output_expires_at, id), limited by batch_size.

    Safety: only deletes same-owner Assets with 'outputs/' keys; soft-deletes
    generated Assets immediately on storage failure to stop expired download signing.

    Returns aggregate counts and ordered key lists.
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    deleted_keys = []
    failed_keys = []
    deleted_count = 0
    failed_count = 0
    retry_count = 0

    # Select expired outputs ready for cleanup
    stmt = (
        select(Project, Asset)
        .join(Asset, Project.output_asset_id == Asset.id)
        .where(
            Project.output_asset_id.is_not(None),
            Project.output_expires_at <= now,
            (Project.cleanup_retry_at.is_(None) | (Project.cleanup_retry_at <= now))
        )
        .order_by(Project.output_expires_at, Project.id)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )

    try:
        result = await db.execute(stmt)
        items = result.all()
        selected_count = len(items)

        for project, asset in items:
            s3_key = asset.s3_key
            is_outputs_prefix = s3_key.startswith("outputs/")
            owners_match = asset.owner_user_id == project.owner_user_id

            # Safety check: only same-owner outputs/ keys may be deleted
            if not is_outputs_prefix or not owners_match:
                reason = (
                    f"key '{s3_key}' does not have outputs/ prefix"
                    if not is_outputs_prefix
                    else "Asset owner does not match Project owner"
                )
                project.cleanup_attempts += 1
                project.cleanup_last_error = f"Safety failure: {reason}"
                delay_seconds = min(60 * (2 ** (project.cleanup_attempts - 1)), 86400)
                project.cleanup_retry_at = now + timedelta(seconds=delay_seconds)
                failed_keys.append(s3_key)
                failed_count += 1
                retry_count += 1
                continue

            # Attempt storage deletion
            try:
                storage.delete_object(s3_key)
            except Exception as exc:
                # Storage failure: soft-delete Asset immediately, schedule retry
                asset.is_deleted = True
                project.cleanup_attempts += 1
                project.cleanup_last_error = str(exc)
                delay_seconds = min(60 * (2 ** (project.cleanup_attempts - 1)), 86400)
                project.cleanup_retry_at = now + timedelta(seconds=delay_seconds)

                failed_keys.append(s3_key)
                failed_count += 1
                retry_count += 1
                continue

            # Success: soft-delete Asset, clear Project output metadata
            asset.is_deleted = True
            project.output_asset_id = None
            project.output_expires_at = None
            project.cleanup_attempts = 0
            project.cleanup_last_error = None
            project.cleanup_retry_at = None

            deleted_keys.append(s3_key)
            deleted_count += 1

        # Single commit after batch processing
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return CleanupResult(
        selected_count=selected_count,
        deleted_count=deleted_count,
        failed_count=failed_count,
        next_retry_count=retry_count,
        deleted_output_keys=deleted_keys,
        failed_output_keys=failed_keys,
    )
