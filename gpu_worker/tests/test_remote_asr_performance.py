from threading import Event
from unittest.mock import AsyncMock, Mock

import pytest

from worker.capabilities.asr.whisper_adapter import Segment, TranscriptionResult
from worker.task_handlers import HANDLERS, HandlerContext


@pytest.mark.asyncio
async def test_remote_asr_resolves_and_downloads_once_with_stage_timings(
    tmp_path, monkeypatch
):
    from worker import task_handlers

    backend = AsyncMock()
    backend.get.return_value = Mock(
        json=lambda: {"video_url": "https://cdn.example/source.mp4"}
    )
    download = AsyncMock(side_effect=lambda _client, _url, destination, **_kwargs: destination.write_bytes(b"video"))
    monkeypatch.setattr(task_handlers, "download_remote_media", download)
    monkeypatch.setattr(
        task_handlers,
        "_extract_remote_audio",
        lambda _video, audio: audio.write_bytes(b"wav"),
    )
    monkeypatch.setattr(
        task_handlers,
        "_extract_first_frame",
        lambda _video, frame: (frame.write_bytes(b"jpeg"), frame)[1],
    )
    upload_started = Event()
    storage = AsyncMock()

    async def upload(_path, _key, _content_type):
        upload_started.set()
        return "https://storage.invalid/object"

    storage.upload_to_s3.side_effect = upload
    storage.delete_from_s3 = AsyncMock()
    adapter = Mock()
    transcription = TranscriptionResult(
        text="真实文案",
        language="zh",
        segments=[Segment(id=0, text="真实文案", start=0, end=1, words=[], avg_logprob=-0.1)],
        duration=1,
        confidence=0.9,
    )

    def transcribe(**_kwargs):
        assert upload_started.wait(1), "uploads must overlap Whisper"
        return transcription

    adapter.transcribe.side_effect = transcribe
    ctx = HandlerContext(
        task_id=42,
        workspace=tmp_path / "task-42",
        storage=storage,
        models={"asr": adapter},
        cancel_check=lambda: False,
        backend_client=backend,
        worker_id="worker-001",
        lease_token="lease-001",
    )

    result = await HANDLERS["asr"](
        ctx,
        {
            "owner_user_id": 5,
            "project_id": 31,
            "remote_douyin": {"video_id": "7123"},
            "timings": {"parse_ms": 12},
        },
    )

    backend.get.assert_awaited_once()
    download.assert_awaited_once()
    adapter.transcribe.assert_called_once()
    assert storage.upload_to_s3.await_count == 2
    assert result["source_video_s3_key"] == (
        "outputs/imports/users/5/projects/31/tasks/42/source.mp4"
    )
    assert result["preview_object_key"] == (
        "outputs/imports/users/5/projects/31/tasks/42/preview.jpg"
    )
    assert result["source_video_mime_type"] == "video/mp4"
    assert result["source_video_size_bytes"] == 5
    assert result["source_video_filename"] == "source.mp4"
    assert result["timings"]["parse_ms"] == 12
    assert result["timings"]["download_ms"] >= 0
    assert result["timings"]["asr_ms"] >= 0
    assert result["timings"]["cleanup_ms"] >= 0
    assert not list(ctx.workspace.glob("douyin-*"))


@pytest.mark.asyncio
async def test_remote_asr_upload_failure_deletes_successful_objects(
    tmp_path, monkeypatch
):
    from worker import task_handlers

    backend = AsyncMock()
    backend.get.return_value = Mock(
        json=lambda: {"video_url": "https://cdn.example/source.mp4"}
    )

    async def download(_client, _url, destination, **_kwargs):
        destination.write_bytes(b"video")

    monkeypatch.setattr(task_handlers, "download_remote_media", download)
    monkeypatch.setattr(
        task_handlers,
        "_extract_remote_audio",
        lambda _video, audio: audio.write_bytes(b"wav"),
    )
    monkeypatch.setattr(
        task_handlers,
        "_extract_first_frame",
        lambda _video, frame: (frame.write_bytes(b"jpeg"), frame)[1],
    )
    adapter = Mock()
    adapter.transcribe.return_value = TranscriptionResult(
        text="真实文案",
        language="zh",
        segments=[],
        duration=1,
        confidence=0.9,
    )
    storage = AsyncMock()

    async def upload(_path, key, _content_type):
        if key.endswith("preview.jpg"):
            raise RuntimeError("preview upload failed")
        return "https://storage.invalid/source"

    storage.upload_to_s3.side_effect = upload
    ctx = HandlerContext(
        task_id=42,
        workspace=tmp_path / "task-42",
        storage=storage,
        models={"asr": adapter},
        cancel_check=lambda: False,
        backend_client=backend,
        worker_id="worker-001",
        lease_token="lease-001",
    )

    with pytest.raises(RuntimeError, match="preview upload failed"):
        await HANDLERS["asr"](
            ctx,
            {
                "owner_user_id": 5,
                "project_id": 31,
                "remote_douyin": {"video_id": "7123"},
            },
        )

    storage.delete_from_s3.assert_awaited_once_with(
        "outputs/imports/users/5/projects/31/tasks/42/source.mp4"
    )
    assert not list(ctx.workspace.glob("douyin-*"))
