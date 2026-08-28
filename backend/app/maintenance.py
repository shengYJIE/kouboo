"""Maintenance command entrypoint"""
import argparse
import asyncio
import json
import math
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select
from app.models.asset import Asset, AssetRole, AssetType
from app.models.task import Task, TaskStatus
from app.models.worker import Worker
from app.services.storage import StorageService
from app.services.output_cleanup import cleanup_expired_outputs
from app.services.temporary_asset_cleanup import cleanup_temporary_assets


@dataclass
class MaintenanceResult:
    """Maintenance command result"""
    exit_code: int
    summary: dict


async def run_generation_queue_status_command(
    db: AsyncSession | None = None,
    *,
    now: datetime | None = None,
) -> MaintenanceResult:
    """Return a read-only snapshot of final-generation queue health."""
    own_db = db is None
    try:
        if now is None:
            now = datetime.now(timezone.utc)
        if own_db:
            from app.db.session import AsyncSessionLocal

            db = AsyncSessionLocal()
        assert db is not None
        queue_depth, oldest_queued_at = (
            await db.execute(
                select(func.count(Task.id), func.min(Task.original_queued_at)).where(
                    Task.required_capability == "video_generation",
                    Task.status == TaskStatus.PENDING,
                )
            )
        ).one()
        queue_depth = int(queue_depth or 0)
        oldest_wait_seconds = 0
        if oldest_queued_at is not None:
            if oldest_queued_at.tzinfo is None:
                oldest_queued_at = oldest_queued_at.replace(tzinfo=timezone.utc)
            oldest_wait_seconds = max(
                0,
                round((now - oldest_queued_at).total_seconds()),
            )

        terminal_tasks = list(
            (
                await db.scalars(
                    select(Task)
                    .where(
                        Task.required_capability == "video_generation",
                        Task.status.in_(
                            (
                                TaskStatus.COMPLETED,
                                TaskStatus.FAILED,
                                TaskStatus.CANCELLED,
                            )
                        ),
                        Task.completed_at.is_not(None),
                    )
                    .order_by(Task.completed_at.desc(), Task.id.desc())
                    .limit(20)
                )
            ).all()
        )
        recent_failure_rate = (
            sum(task.status == TaskStatus.FAILED for task in terminal_tasks)
            / len(terminal_tasks)
            if terminal_tasks
            else 0.0
        )
        realtime_factors: list[float] = []
        for task in terminal_tasks:
            if (
                task.status != TaskStatus.COMPLETED
                or task.started_at is None
                or task.completed_at is None
            ):
                continue
            try:
                duration_ms = json.loads(task.output_data or "{}").get("duration_ms")
            except (AttributeError, json.JSONDecodeError):
                continue
            if not isinstance(duration_ms, (int, float)) or duration_ms <= 0:
                continue
            started_at = task.started_at
            completed_at = task.completed_at
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=timezone.utc)
            if completed_at.tzinfo is None:
                completed_at = completed_at.replace(tzinfo=timezone.utc)
            elapsed_seconds = (completed_at - started_at).total_seconds()
            if elapsed_seconds > 0:
                realtime_factors.append(elapsed_seconds / (duration_ms / 1000))
        p50_realtime_factor = (
            round(median(realtime_factors), 3) if realtime_factors else None
        )
        p95_realtime_factor = None
        if realtime_factors:
            ordered_factors = sorted(realtime_factors)
            p95_realtime_factor = round(
                ordered_factors[math.ceil(0.95 * len(ordered_factors)) - 1],
                3,
            )

        stale_workers = list(
            (
                await db.scalars(
                    select(Worker.worker_id)
                    .where(Worker.last_seen_at < now - timedelta(seconds=30))
                    .order_by(Worker.worker_id.asc())
                )
            ).all()
        )
        alerts = []
        if queue_depth >= 15:
            alerts.append("QUEUE_DEPTH_HIGH")
        if oldest_wait_seconds > 900:
            alerts.append("OLDEST_WAIT_HIGH")
        if recent_failure_rate > 0.05:
            alerts.append("RECENT_FAILURE_RATE_HIGH")
        if p95_realtime_factor is not None and p95_realtime_factor > 3.0:
            alerts.append("P95_REALTIME_FACTOR_HIGH")
        if stale_workers:
            alerts.append("WORKER_STALE")

        return MaintenanceResult(
            exit_code=0,
            summary={
                "queue_depth": queue_depth,
                "oldest_wait_seconds": oldest_wait_seconds,
                "recent_failure_rate": recent_failure_rate,
                "p50_realtime_factor": p50_realtime_factor,
                "p95_realtime_factor": p95_realtime_factor,
                "stale_workers": stale_workers,
                "alerts": alerts,
            },
        )
    except Exception:
        return MaintenanceResult(exit_code=1, summary={})
    finally:
        if own_db and db is not None:
            await db.close()


async def run_cleanup_command(
    db: AsyncSession | None = None,
    storage: StorageService | None = None,
    *,
    batch_size: int = 100,
    now: datetime | None = None,
) -> MaintenanceResult:
    """
    Run cleanup-expired-outputs maintenance command.

    Per-object failures (storage delete, safety checks) return exit code 0 with summary.
    Infrastructure failures (DB session, commit) return exit code 1.
    """
    if now is None:
        now = datetime.now(timezone.utc)

    # Construct dependencies if not provided
    own_db = db is None
    own_storage = storage is None

    try:
        if own_db:
            from app.db.session import AsyncSessionLocal
            db = AsyncSessionLocal()
        if own_storage:
            from app.services.storage import get_storage_service
            storage = get_storage_service()

        assert db is not None
        assert storage is not None

        result = await cleanup_expired_outputs(
            db=db,
            storage=storage,
            now=now,
            batch_size=batch_size,
        )

        summary = {
            "selected": result.selected_count,
            "deleted": result.deleted_count,
            "failed": result.failed_count,
            "next_retry": result.next_retry_count,
        }

        return MaintenanceResult(exit_code=0, summary=summary)

    except Exception:
        # Infrastructure-level failure
        return MaintenanceResult(exit_code=1, summary={})

    finally:
        if own_db and db is not None:
            await db.close()


async def run_temporary_cleanup_command(
    db: AsyncSession | None = None,
    storage: StorageService | None = None,
    *,
    older_than_hours: int = 24,
    batch_size: int = 100,
    now: datetime | None = None,
) -> MaintenanceResult:
    """Delete old project temporary assets in a bounded batch."""
    if now is None:
        now = datetime.now(timezone.utc)
    own_db = db is None
    try:
        if own_db:
            from app.db.session import AsyncSessionLocal
            db = AsyncSessionLocal()
        if storage is None:
            from app.services.storage import get_storage_service
            storage = get_storage_service()
        assert db is not None
        result = await cleanup_temporary_assets(
            db,
            storage,
            older_than=now - timedelta(hours=older_than_hours),
            batch_size=batch_size,
        )
        return MaintenanceResult(
            exit_code=0,
            summary={
                "selected": result.selected_count,
                "deleted": result.deleted_count,
                "failed": result.failed_count,
                "skipped_active": result.skipped_active_count,
            },
        )
    except Exception:
        return MaintenanceResult(exit_code=1, summary={})
    finally:
        if own_db and db is not None:
            await db.close()


async def run_material_preview_backfill_command(
    db: AsyncSession | None = None,
    *,
    batch_size: int = 100,
) -> MaintenanceResult:
    """Queue missing previews for a bounded batch of permanent video materials."""
    from app.assets.preparation_service import prepare_asset

    own_db = db is None
    try:
        if own_db:
            from app.db.session import AsyncSessionLocal
            db = AsyncSessionLocal()
        assert db is not None
        assets = list(
            (
                await db.scalars(
                    select(Asset)
                    .where(
                        Asset.is_deleted.is_(False),
                        Asset.is_temporary.is_(False),
                        Asset.asset_role == AssetRole.MATERIAL,
                        Asset.asset_type == AssetType.VIDEO,
                        Asset.preview_object_key.is_(None),
                    )
                    .order_by(Asset.id.asc())
                    .limit(batch_size)
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )
        queued = skipped = failed = 0
        for asset in assets:
            try:
                task = await prepare_asset(
                    db,
                    asset=asset,
                    owner_user_id=asset.owner_user_id,
                    voice_reference_text=None,
                )
                if task is None:
                    skipped += 1
                else:
                    queued += 1
            except Exception:
                failed += 1
        await db.commit()
        return MaintenanceResult(
            exit_code=0,
            summary={
                "selected": len(assets),
                "queued": queued,
                "skipped": skipped,
                "failed": failed,
            },
        )
    except Exception:
        if db is not None:
            await db.rollback()
        return MaintenanceResult(exit_code=1, summary={})
    finally:
        if own_db and db is not None:
            await db.close()


async def main_async():
    """Async CLI entrypoint"""
    parser = argparse.ArgumentParser(
        prog="python -m app.maintenance",
        description="Kouboo maintenance commands",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    cleanup_parser = subparsers.add_parser(
        "cleanup-expired-outputs",
        help="Delete expired generated outputs in bounded batches",
    )
    cleanup_parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Maximum number of outputs to process (default: 100)",
    )

    temporary_parser = subparsers.add_parser(
        "cleanup-temporary-assets",
        help="Delete old unreferenced project temporary assets",
    )
    temporary_parser.add_argument("--older-than-hours", type=int, default=24)
    temporary_parser.add_argument("--batch-size", type=int, default=100)

    preview_parser = subparsers.add_parser(
        "backfill-material-previews",
        help="Queue previews for permanent video materials",
    )
    preview_parser.add_argument("--batch-size", type=int, default=100)

    subparsers.add_parser(
        "generation-queue-status",
        help="Print a read-only generation queue health snapshot",
    )

    args = parser.parse_args()

    if args.command == "cleanup-expired-outputs":
        result = await run_cleanup_command(batch_size=args.batch_size)
        print(json.dumps(result.summary))
        sys.exit(result.exit_code)
    if args.command == "cleanup-temporary-assets":
        result = await run_temporary_cleanup_command(
            older_than_hours=args.older_than_hours,
            batch_size=args.batch_size,
        )
        print(json.dumps(result.summary))
        sys.exit(result.exit_code)
    if args.command == "backfill-material-previews":
        result = await run_material_preview_backfill_command(
            batch_size=args.batch_size,
        )
        print(json.dumps(result.summary))
        sys.exit(result.exit_code)
    if args.command == "generation-queue-status":
        result = await run_generation_queue_status_command()
        print(json.dumps(result.summary))
        sys.exit(result.exit_code)


def main():
    """Sync CLI entrypoint wrapper"""
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
