"""Materialize parsed public media as private, owner-scoped assets."""
import asyncio
from time import perf_counter
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.imports.douyin.models import ImportResult
from app.models.asset import Asset, AssetRole, AssetType
from app.models.project import Project
from app.services import ssrf_guard
from app.services.storage import StorageService, get_storage_service
from app.services.task_dispatcher import TaskDispatcher


@dataclass(frozen=True)
class PreparedImport:
    project_id: int
    video_asset_id: int | None
    source_audio_asset_id: int | None
    transcription_task_id: int


async def _download(url: str, destination: Path) -> int:
    timeout = httpx.Timeout(120, connect=10)
    async with httpx.AsyncClient(timeout=timeout) as client:
        return await ssrf_guard.download_to_file(
            client,
            url,
            destination,
            headers={"User-Agent": "Kouboo/0.1", "Accept-Encoding": "identity"},
        )


def _extract_audio(video_path: Path, audio_path: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(audio_path),
        ],
        check=True,
        capture_output=True,
        timeout=300,
    )


async def prepare_douyin_import(
    *,
    result: ImportResult,
    owner_user_id: int,
    db: AsyncSession,
    storage: StorageService | None = None,
    downloader=_download,
    extractor=_extract_audio,
) -> PreparedImport:
    """Download, extract, persist, and enqueue ASR in one owner transaction."""
    storage = storage or get_storage_service()
    uploaded_keys: list[str] = []

    with TemporaryDirectory(prefix="kouboo-import-") as directory:
        workspace = Path(directory)
        video_path = workspace / "source.mp4"
        audio_path = workspace / "source.wav"
        try:
            await downloader(result.video_url, video_path)
            await asyncio.to_thread(extractor, video_path, audio_path)
            if not audio_path.is_file() or audio_path.stat().st_size == 0:
                raise RuntimeError("FFmpeg did not produce source audio")

            token = uuid4().hex
            video_key = storage.get_user_asset_key(
                owner_user_id, AssetType.VIDEO.value, f"{token}.mp4"
            )
            audio_key = storage.get_user_asset_key(
                owner_user_id, AssetType.AUDIO.value, f"{token}.wav"
            )
            uploaded_keys.append(video_key)
            await asyncio.to_thread(
                storage.upload_file, video_path, video_key, "video/mp4"
            )
            uploaded_keys.append(audio_key)
            await asyncio.to_thread(
                storage.upload_file, audio_path, audio_key, "audio/wav"
            )

            video = Asset(
                owner_user_id=owner_user_id,
                asset_type=AssetType.VIDEO,
                asset_role=AssetRole.SOURCE,
                filename=f"抖音-{result.video_id}.mp4",
                s3_key=video_key,
                mime_type="video/mp4",
                size_bytes=video_path.stat().st_size,
            )
            audio = Asset(
                owner_user_id=owner_user_id,
                asset_type=AssetType.AUDIO,
                asset_role=AssetRole.SOURCE,
                filename=f"抖音-{result.video_id}-原声.wav",
                s3_key=audio_key,
                mime_type="audio/wav",
                size_bytes=audio_path.stat().st_size,
            )
            db.add_all([video, audio])
            await db.flush()

            full_title = result.title or "抖音口播项目"
            project = Project(
                owner_user_id=owner_user_id,
                title=full_title[:255],
                config_json=json.dumps(
                    {
                        "schema_version": 1,
                        "script": "",
                        "source_video_asset_id": video.id,
                        "source_audio_asset_id": audio.id,
                        "source": {
                            "platform": "douyin",
                            "video_id": result.video_id,
                            "title": full_title,
                            "description": result.description,
                            "author": result.author,
                        },
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            )
            db.add(project)
            await db.flush()
            task = await TaskDispatcher(db, owner_user_id).dispatch(
                capability="asr",
                payload={"asset_id": audio.id, "project_id": project.id, "language": "zh"},
                project_id=project.id,
                asset_ids=(audio.id,),
            )
            return PreparedImport(
                project_id=project.id,
                video_asset_id=video.id,
                source_audio_asset_id=audio.id,
                transcription_task_id=task.id,
            )
        except Exception:
            await db.rollback()
            for key in uploaded_keys:
                try:
                    await asyncio.to_thread(storage.delete_object, key)
                except Exception:
                    pass
            raise


async def prepare_remote_douyin_import(
    *,
    result: ImportResult,
    owner_user_id: int,
    db: AsyncSession,
    parse_ms: int = 0,
) -> PreparedImport:
    """Create an asset-free project and remote ASR task for a Douyin source."""
    canonical_url = f"https://www.douyin.com/video/{result.video_id}"
    full_title = result.title or "抖音口播项目"
    project = Project(
        owner_user_id=owner_user_id,
        title=full_title[:255],
        config_json=json.dumps(
            {
                "schema_version": 1,
                "script": "",
                "source": {
                    "platform": "douyin",
                    "video_id": result.video_id,
                    "canonical_url": canonical_url,
                    "title": full_title,
                    "description": result.description,
                    "author": result.author,
                },
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
    )
    try:
        task_create_started = perf_counter()
        db.add(project)
        await db.flush()
        task = await TaskDispatcher(db, owner_user_id).dispatch(
            capability="asr",
            payload={
                "owner_user_id": owner_user_id,
                "project_id": project.id,
                "language": "zh",
                "remote_douyin": {
                    "canonical_url": canonical_url,
                    "video_id": result.video_id,
                    "video_url": result.video_url,
                },
                "timings": {"parse_ms": parse_ms},
            },
            project_id=project.id,
            asset_ids=(),
        )
        payload = json.loads(task.input_data)
        payload["timings"]["task_create_ms"] = round(
            (perf_counter() - task_create_started) * 1000
        )
        task.input_data = json.dumps(payload, separators=(",", ":"))
        await db.commit()
        return PreparedImport(project.id, None, None, task.id)
    except Exception:
        await db.rollback()
        raise


async def prepare_uploaded_asset(
    *,
    asset_id: int,
    owner_user_id: int,
    db: AsyncSession,
    storage: StorageService | None = None,
    extractor=_extract_audio,
) -> PreparedImport:
    """Prepare one already-uploaded private audio or video source."""
    asset = await db.scalar(
        select(Asset).where(
            Asset.id == asset_id,
            Asset.owner_user_id == owner_user_id,
            Asset.is_deleted.is_(False),
        )
    )
    if asset is None:
        raise LookupError("source asset not found")
    if asset.asset_role != AssetRole.SOURCE:
        raise ValueError("asset must have source role")

    storage = storage or get_storage_service()
    audio = asset if asset.asset_type == AssetType.AUDIO else None
    video_id = asset.id if asset.asset_type == AssetType.VIDEO else None
    uploaded_key: str | None = None

    try:
        if asset.asset_type == AssetType.VIDEO:
            with TemporaryDirectory(prefix="kouboo-upload-") as directory:
                workspace = Path(directory)
                video_path = workspace / "source.input"
                audio_path = workspace / "source.wav"
                await asyncio.to_thread(storage.download_file, asset.s3_key, video_path)
                await asyncio.to_thread(extractor, video_path, audio_path)
                if not audio_path.is_file() or audio_path.stat().st_size == 0:
                    raise RuntimeError("FFmpeg did not produce source audio")
                uploaded_key = storage.get_user_asset_key(
                    owner_user_id,
                    AssetType.AUDIO.value,
                    f"{uuid4().hex}.wav",
                )
                await asyncio.to_thread(
                    storage.upload_file,
                    audio_path,
                    uploaded_key,
                    "audio/wav",
                )
                audio = Asset(
                    owner_user_id=owner_user_id,
                    asset_type=AssetType.AUDIO,
                    asset_role=AssetRole.SOURCE,
                    filename=f"{Path(asset.filename).stem}-原声.wav",
                    s3_key=uploaded_key,
                    mime_type="audio/wav",
                    size_bytes=audio_path.stat().st_size,
                )
                db.add(audio)
                await db.flush()
        elif asset.asset_type != AssetType.AUDIO:
            raise ValueError("source asset must be audio or video")

        assert audio is not None
        project = Project(
            owner_user_id=owner_user_id,
            title=Path(asset.filename).stem or "本地口播项目",
            config_json=json.dumps(
                {
                    "schema_version": 1,
                    "script": "",
                    **(
                        {"source_video_asset_id": video_id}
                        if video_id is not None
                        else {}
                    ),
                    "source_audio_asset_id": audio.id,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            ),
        )
        db.add(project)
        await db.flush()
        task = await TaskDispatcher(db, owner_user_id).dispatch(
            capability="asr",
            payload={"asset_id": audio.id, "project_id": project.id, "language": "zh"},
            project_id=project.id,
            asset_ids=(audio.id,),
        )
        return PreparedImport(
            project_id=project.id,
            video_asset_id=video_id,
            source_audio_asset_id=audio.id,
            transcription_task_id=task.id,
        )
    except Exception:
        await db.rollback()
        if uploaded_key is not None:
            try:
                await asyncio.to_thread(storage.delete_object, uploaded_key)
            except Exception:
                pass
        raise
