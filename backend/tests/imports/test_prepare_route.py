import json
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.imports.douyin.models import ImportResult
from app.models.asset import Asset, AssetType
from app.models.asset import AssetRole
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.services.ssrf_guard import UnsafeURL


def parsed_result() -> ImportResult:
    return ImportResult(
        video_id="7123456789012345678",
        title="公开口播样本",
        video_url="https://media.example/video.mp4",
        cover_url="https://media.example/cover.jpg",
        description="测试描述",
        author="测试作者",
        duration=12.5,
        channel_used="primary",
    )


@pytest.mark.asyncio
async def test_douyin_route_returns_owned_asset_and_asr_ids(
    client, test_user, auth_headers, monkeypatch
):
    import app.imports.routes as routes

    async def parse(_self, _url):
        return parsed_result()

    async def prepare(**_kwargs):
        return SimpleNamespace(
            project_id=31,
            video_asset_id=32,
            source_audio_asset_id=33,
            transcription_task_id=34,
        )

    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)
    monkeypatch.setattr(routes, "prepare_douyin_import", prepare, raising=False)

    response = await client.post(
        "/imports/douyin",
        json={"share_text": "https://www.douyin.com/video/7123456789012345678"},
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == 202
    assert response.json()["project_id"] == 31
    assert response.json()["video_asset_id"] == 32
    assert response.json()["source_audio_asset_id"] == 33
    assert response.json()["transcription_task_id"] == 34


@pytest.mark.asyncio
async def test_douyin_transcript_only_returns_null_assets(
    client, test_user, auth_headers, monkeypatch
):
    import app.imports.routes as routes

    async def parse(_self, _url):
        return parsed_result()

    async def prepare_remote(**kwargs):
        assert kwargs["result"].video_id == parsed_result().video_id
        return SimpleNamespace(
            project_id=31,
            video_asset_id=None,
            source_audio_asset_id=None,
            transcription_task_id=34,
        )

    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)
    monkeypatch.setattr(routes, "prepare_remote_douyin_import", prepare_remote)
    response = await client.post(
        "/imports/douyin",
        json={
            "share_text": "https://www.douyin.com/video/7123456789012345678",
            "transcript_only": True,
        },
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == 202
    assert response.json()["video_asset_id"] is None
    assert response.json()["source_audio_asset_id"] is None
    assert response.json()["transcription_task_id"] == 34


@pytest.mark.asyncio
async def test_douyin_without_transcript_only_keeps_legacy_assets(
    client, test_user, auth_headers, monkeypatch
):
    import app.imports.routes as routes

    async def parse(_self, _url):
        return parsed_result()

    async def prepare(**_kwargs):
        return SimpleNamespace(
            project_id=31,
            video_asset_id=32,
            source_audio_asset_id=33,
            transcription_task_id=34,
        )

    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)
    monkeypatch.setattr(routes, "prepare_douyin_import", prepare)
    response = await client.post(
        "/imports/douyin",
        json={"share_text": "https://www.douyin.com/video/7123456789012345678"},
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == 202
    assert response.json()["video_asset_id"] == 32
    assert response.json()["source_audio_asset_id"] == 33


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "status_code", "code"),
    [
        (RuntimeError("ffmpeg failed"), 502, "MEDIA_PREPARE_FAILED"),
        (
            httpx.ConnectError(
                "connect failed", request=httpx.Request("GET", "https://media.example")
            ),
            502,
            "MEDIA_PREPARE_FAILED",
        ),
        (UnsafeURL("unsafe media peer"), 403, "SSRF_BLOCKED"),
    ],
)
async def test_douyin_route_maps_prepare_failures(
    client, test_user, auth_headers, monkeypatch, error, status_code, code
):
    import app.imports.routes as routes

    async def parse(_self, _url):
        return parsed_result()

    async def prepare(**_kwargs):
        raise error

    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)
    monkeypatch.setattr(routes, "prepare_douyin_import", prepare)
    response = await client.post(
        "/imports/douyin",
        json={"share_text": "https://www.douyin.com/video/7123456789012345678"},
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == status_code
    assert response.json()["detail"]["code"] == code


@pytest.mark.asyncio
async def test_douyin_route_maps_persistence_failure(
    client, test_user, auth_headers, monkeypatch
):
    import app.imports.routes as routes

    async def parse(_self, _url):
        return parsed_result()

    async def prepare(**_kwargs):
        raise SQLAlchemyError("database write failed")

    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)
    monkeypatch.setattr(routes, "prepare_douyin_import", prepare)
    response = await client.post(
        "/imports/douyin",
        json={"share_text": "https://www.douyin.com/video/7672355797250344649"},
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == 502
    assert response.json()["detail"] == {
        "code": "IMPORT_PERSIST_FAILED",
        "message": "抖音素材已解析，但项目保存失败",
        "retryable": False,
    }


@pytest.mark.asyncio
async def test_douyin_route_does_not_log_persistence_parameters(
    client, test_user, auth_headers, monkeypatch, caplog
):
    import app.imports.routes as routes

    async def parse(_self, _url):
        return parsed_result()

    async def prepare(**_kwargs):
        raise IntegrityError(
            "INSERT INTO assets (s3_key) VALUES (:s3_key)",
            {"s3_key": "users/7/assets/video/private-object.mp4"},
            RuntimeError("database write failed"),
        )

    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)
    monkeypatch.setattr(routes, "prepare_douyin_import", prepare)

    with caplog.at_level(logging.ERROR, logger=routes.__name__):
        response = await client.post(
            "/imports/douyin",
            json={"share_text": "https://www.douyin.com/video/7672355797250344649"},
            headers=auth_headers(test_user.id),
        )

    assert response.status_code == 502
    assert "private-object.mp4" not in caplog.text
    assert "INSERT INTO assets" not in caplog.text


@pytest.mark.asyncio
async def test_prepare_douyin_import_creates_private_assets_project_and_asr(
    db_session, test_user, tmp_path
):
    from app.imports.media import prepare_douyin_import

    uploaded = []

    class Storage:
        def get_user_asset_key(self, user_id, asset_type, filename):
            return f"users/{user_id}/assets/{asset_type}/{filename}"

        def upload_file(self, path, key, content_type):
            uploaded.append((Path(path).name, key, content_type))

        def delete_object(self, key):
            raise AssertionError(f"unexpected cleanup: {key}")

    async def download(_url, destination):
        destination.write_bytes(b"video")
        return 5

    def extract(_video, destination):
        destination.write_bytes(b"wav")

    result = parsed_result()
    result.title = "长" * 300
    result.description = "完整作品描述"
    result.author = "测试作者"

    prepared = await prepare_douyin_import(
        result=result,
        owner_user_id=test_user.id,
        db=db_session,
        storage=Storage(),
        downloader=download,
        extractor=extract,
    )

    video = await db_session.get(Asset, prepared.video_asset_id)
    audio = await db_session.get(Asset, prepared.source_audio_asset_id)
    project = await db_session.get(Project, prepared.project_id)
    task = await db_session.get(Task, prepared.transcription_task_id)
    assert video is not None and video.asset_type == AssetType.VIDEO
    assert audio is not None and audio.asset_type == AssetType.AUDIO
    assert project is not None and project.owner_user_id == test_user.id
    config = json.loads(project.config_json)
    assert project.title == "长" * 255
    assert config["source"] == {
        "platform": "douyin",
        "video_id": result.video_id,
        "title": "长" * 300,
        "description": "完整作品描述",
        "author": "测试作者",
    }
    assert task is not None and task.required_capability == "asr"
    assert task.owner_user_id == test_user.id
    assert len(uploaded) == 2


@pytest.mark.asyncio
async def test_prepare_remote_douyin_import_creates_asset_free_asr_task(
    db_session, test_user
):
    from app.imports.media import prepare_remote_douyin_import

    result = parsed_result()
    prepared = await prepare_remote_douyin_import(
        result=result,
        owner_user_id=test_user.id,
        db=db_session,
    )

    project = await db_session.get(Project, prepared.project_id)
    task = await db_session.get(Task, prepared.transcription_task_id)
    config = json.loads(project.config_json)
    payload = json.loads(task.input_data)

    assert prepared.video_asset_id is None
    assert prepared.source_audio_asset_id is None
    assert await db_session.scalar(select(func.count(Asset.id))) == 0
    assert "source_video_asset_id" not in config
    assert "source_audio_asset_id" not in config
    assert result.video_url not in project.config_json
    assert payload == {
        "owner_user_id": test_user.id,
        "project_id": project.id,
        "language": "zh",
        "remote_douyin": {
            "canonical_url": f"https://www.douyin.com/video/{result.video_id}",
            "video_id": result.video_id,
            "video_url": result.video_url,
        },
        "timings": {"parse_ms": 0, "task_create_ms": payload["timings"]["task_create_ms"]},
    }


@pytest.mark.asyncio
async def test_prepare_douyin_import_cleans_objects_when_dispatch_fails(
    db_session, test_user, monkeypatch
):
    from app.imports.media import prepare_douyin_import
    from app.services.task_dispatcher import TaskDispatcher

    uploaded = []
    deleted = []

    class Storage:
        def get_user_asset_key(self, user_id, asset_type, filename):
            return f"users/{user_id}/assets/{asset_type}/{filename}"

        def upload_file(self, path, key, content_type):
            uploaded.append(key)

        def delete_object(self, key):
            deleted.append(key)

    async def download(_url, destination):
        destination.write_bytes(b"video")
        return 5

    def extract(_video, destination):
        destination.write_bytes(b"wav")

    async def fail_dispatch(self, **kwargs):
        raise RuntimeError("dispatch unavailable")

    monkeypatch.setattr(TaskDispatcher, "dispatch", fail_dispatch)

    with pytest.raises(RuntimeError, match="dispatch unavailable"):
        await prepare_douyin_import(
            result=parsed_result(),
            owner_user_id=test_user.id,
            db=db_session,
            storage=Storage(),
            downloader=download,
            extractor=extract,
        )

    assert deleted == uploaded
    assert await db_session.scalar(select(Asset).limit(1)) is None


@pytest.mark.asyncio
async def test_prepare_douyin_import_cleans_all_keys_when_second_upload_fails(
    db_session, test_user
):
    from app.imports.media import prepare_douyin_import

    attempted = []
    deleted = []

    class Storage:
        def get_user_asset_key(self, user_id, asset_type, filename):
            return f"users/{user_id}/assets/{asset_type}/{filename}"

        def upload_file(self, path, key, content_type):
            attempted.append(key)
            if len(attempted) == 2:
                raise RuntimeError("second upload failed")

        def delete_object(self, key):
            deleted.append(key)

    async def download(_url, destination):
        destination.write_bytes(b"video")
        return 5

    def extract(_video, destination):
        destination.write_bytes(b"wav")

    with pytest.raises(RuntimeError, match="second upload failed"):
        await prepare_douyin_import(
            result=parsed_result(),
            owner_user_id=test_user.id,
            db=db_session,
            storage=Storage(),
            downloader=download,
            extractor=extract,
        )

    assert deleted == attempted


@pytest.mark.asyncio
async def test_safe_media_download_removes_oversized_partial_file(
    tmp_path, monkeypatch
):
    from app.services import ssrf_guard

    class Response:
        status_code = 200
        headers = {}

        def raise_for_status(self):
            return None

        async def aiter_bytes(self):
            yield b"1234"
            yield b"5678"

    class Stream:
        async def __aenter__(self):
            return Response()

        async def __aexit__(self, *_args):
            return None

    class Client:
        def stream(self, *_args, **_kwargs):
            return Stream()

    async def allow(*_args):
        return None

    monkeypatch.setattr(ssrf_guard, "validate_initial_url", allow)
    monkeypatch.setattr(ssrf_guard, "validate_connected_peer", allow)
    destination = tmp_path / "partial.mp4"

    with pytest.raises(ssrf_guard.UnsafeURL, match="响应大小超过限制"):
        await ssrf_guard.download_to_file(
            Client(),
            "https://media.example/video.mp4",
            destination,
            max_bytes=6,
        )

    assert not destination.exists()


@pytest.mark.asyncio
async def test_prepare_uploaded_video_extracts_audio_and_dispatches_asr(
    db_session, test_user
):
    from app.imports.media import prepare_uploaded_asset

    video = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.VIDEO,
        asset_role=AssetRole.SOURCE,
        filename="local.mp4",
        s3_key=f"users/{test_user.id}/assets/video/local.mp4",
        mime_type="video/mp4",
        size_bytes=5,
    )
    db_session.add(video)
    await db_session.commit()
    await db_session.refresh(video)

    class Storage:
        def get_user_asset_key(self, user_id, asset_type, filename):
            return f"users/{user_id}/assets/{asset_type}/{filename}"

        def download_file(self, key, destination):
            destination.write_bytes(b"video")

        def upload_file(self, path, key, content_type):
            return None

        def delete_object(self, key):
            raise AssertionError(f"unexpected cleanup: {key}")

    def extract(_video, destination):
        destination.write_bytes(b"wav")

    prepared = await prepare_uploaded_asset(
        asset_id=video.id,
        owner_user_id=test_user.id,
        db=db_session,
        storage=Storage(),
        extractor=extract,
    )

    audio = await db_session.get(Asset, prepared.source_audio_asset_id)
    task = await db_session.get(Task, prepared.transcription_task_id)
    assert prepared.video_asset_id == video.id
    assert audio is not None and audio.asset_role == AssetRole.SOURCE
    assert task is not None and task.required_capability == "asr"


@pytest.mark.asyncio
async def test_prepare_uploaded_asset_is_owner_scoped(
    client, test_user, auth_headers, db_session
):
    other_user = User(email="private-import@example.com", hashed_password="test")
    db_session.add(other_user)
    await db_session.flush()
    asset = Asset(
        owner_user_id=other_user.id,
        asset_type=AssetType.AUDIO,
        asset_role=AssetRole.SOURCE,
        filename="private.wav",
        s3_key=f"users/{other_user.id}/assets/audio/private.wav",
        mime_type="audio/wav",
        size_bytes=5,
    )
    db_session.add(asset)
    await db_session.commit()

    response = await client.post(
        f"/imports/assets/{asset.id}/prepare",
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == 404
