import json
from time import perf_counter
from unittest.mock import AsyncMock

import pytest

from app.imports.douyin.models import ImportResult
from app.models.task import Task


@pytest.mark.asyncio
async def test_remote_import_reuses_the_single_parse_result(
    client, auth_headers, db_session, test_user, monkeypatch
):
    from app.imports import routes

    parsed = ImportResult(
        video_id="7123456789012345678",
        title="测试视频",
        video_url="https://cdn.example/video.mp4?ephemeral=1",
        cover_url="https://cdn.example/cover.jpg",
        description="description",
        author="author",
        duration=10.0,
        channel_used="primary",
    )
    parse = AsyncMock(return_value=parsed)
    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)

    started = perf_counter()
    response = await client.post(
        "/imports/douyin",
        json={
            "share_text": "https://www.douyin.com/video/7123456789012345678",
            "transcript_only": True,
        },
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == 202
    assert perf_counter() - started < 3
    parse.assert_awaited_once()
    task = await db_session.get(Task, response.json()["transcription_task_id"])
    payload = json.loads(task.input_data)
    assert payload["remote_douyin"]["video_url"] == parsed.video_url
    assert payload["timings"]["parse_ms"] >= 0
    assert payload["timings"]["task_create_ms"] >= 0
    task_response = await client.get(
        f"/tasks/{task.id}", headers=auth_headers(test_user.id)
    )
    assert parsed.video_url not in task_response.json()["input_data"]
