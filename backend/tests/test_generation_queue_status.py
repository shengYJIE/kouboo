import json
import sys
from datetime import datetime, timedelta, timezone

import pytest

from app import maintenance
from app.models.task import Task, TaskStatus, TaskType
from app.models.worker import Worker


NOW = datetime(2026, 8, 16, 12, 0, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_generation_queue_status_reports_required_metrics(db):
    result = await maintenance.run_generation_queue_status_command(db=db, now=NOW)

    assert result.exit_code == 0
    assert set(result.summary) == {
        "queue_depth",
        "oldest_wait_seconds",
        "recent_failure_rate",
        "p50_realtime_factor",
        "p95_realtime_factor",
        "stale_workers",
        "alerts",
    }


@pytest.mark.asyncio
async def test_generation_queue_status_computes_metrics_and_alerts(db):
    for index in range(15):
        db.add(
            Task(
                owner_user_id=index + 1,
                task_type=TaskType.VIDEO_GENERATION,
                status=TaskStatus.PENDING,
                required_capability="video_generation",
                input_data="{}",
                original_queued_at=NOW - timedelta(seconds=1000 - index),
            )
        )
    db.add_all(
        [
            Task(
                owner_user_id=20,
                task_type=TaskType.VIDEO_GENERATION,
                status=TaskStatus.COMPLETED,
                required_capability="video_generation",
                input_data="{}",
                output_data=json.dumps({"duration_ms": 5000}),
                started_at=NOW - timedelta(seconds=10),
                completed_at=NOW,
            ),
            Task(
                owner_user_id=21,
                task_type=TaskType.VIDEO_GENERATION,
                status=TaskStatus.COMPLETED,
                required_capability="video_generation",
                input_data="{}",
                output_data=json.dumps({"duration_ms": 5000}),
                started_at=NOW - timedelta(seconds=20),
                completed_at=NOW - timedelta(seconds=1),
            ),
            Task(
                owner_user_id=22,
                task_type=TaskType.VIDEO_GENERATION,
                status=TaskStatus.FAILED,
                required_capability="video_generation",
                input_data="{}",
                completed_at=NOW - timedelta(seconds=2),
            ),
            Worker(
                worker_id="stale-worker",
                capabilities_json='["video_generation"]',
                model_versions_json="{}",
                available_vram_mib=24576,
                max_concurrency=1,
                last_seen_at=NOW - timedelta(seconds=31),
            ),
            Worker(
                worker_id="fresh-worker",
                capabilities_json='["video_generation"]',
                model_versions_json="{}",
                available_vram_mib=24576,
                max_concurrency=1,
                last_seen_at=NOW - timedelta(seconds=29),
            ),
        ]
    )
    await db.commit()

    result = await maintenance.run_generation_queue_status_command(db=db, now=NOW)

    assert result.summary == {
        "queue_depth": 15,
        "oldest_wait_seconds": 1000,
        "recent_failure_rate": pytest.approx(1 / 3),
        "p50_realtime_factor": 2.9,
        "p95_realtime_factor": 3.8,
        "stale_workers": ["stale-worker"],
        "alerts": [
            "QUEUE_DEPTH_HIGH",
            "OLDEST_WAIT_HIGH",
            "RECENT_FAILURE_RATE_HIGH",
            "P95_REALTIME_FACTOR_HIGH",
            "WORKER_STALE",
        ],
    }


@pytest.mark.asyncio
async def test_generation_queue_status_is_available_from_cli(monkeypatch, capsys):
    async def fake_command():
        return maintenance.MaintenanceResult(
            exit_code=0,
            summary={"queue_depth": 0},
        )

    monkeypatch.setattr(
        maintenance,
        "run_generation_queue_status_command",
        fake_command,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["python -m app.maintenance", "generation-queue-status"],
    )

    with pytest.raises(SystemExit) as exc_info:
        await maintenance.main_async()

    assert exc_info.value.code == 0
    assert json.loads(capsys.readouterr().out) == {"queue_depth": 0}
