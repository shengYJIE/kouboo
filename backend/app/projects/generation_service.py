"""Owner-scoped dispatch for complete video generation."""
import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset, AssetRole, AssetType, AssetPreparationStatus
from app.models.project import Project
from app.models.task import Task
from app.projects.visual_config import sanitize_project_visuals
from app.schemas.project import ProjectGenerateRequest
from app.services.task_dispatcher import TaskDispatcher


class AssetNotReadyError(Exception):
    """Asset is not ready for generation."""
    pass


class GenerationService:
    def __init__(self, db: AsyncSession, owner_user_id: int):
        self.db = db
        self.owner_user_id = owner_user_id

    async def dispatch(
        self,
        project_id: int,
        request: ProjectGenerateRequest,
    ) -> Task:
        project = await self.db.scalar(
            select(Project).where(
                Project.id == project_id,
                Project.owner_user_id == self.owner_user_id,
            )
        )
        if project is None:
            raise ValueError("invalid reference")

        config = json.loads(project.config_json)
        visuals = sanitize_project_visuals(config)
        scenes = config.get("scenes", [])
        if not isinstance(scenes, list):
            raise ValueError("invalid project config")
        scene_asset_ids: set[int] = set()
        for scene in scenes:
            if not isinstance(scene, dict):
                raise ValueError("invalid project config")
            asset_id = scene.get("asset_id")
            mode = str(scene.get("mode", "")).lower()
            if asset_id is None and mode in {"pip", "fullscreen"}:
                raise ValueError("invalid reference")
            if asset_id is not None:
                if type(asset_id) is not int or asset_id <= 0:
                    raise ValueError("invalid reference")
                scene_asset_ids.add(asset_id)
        speech_segments = config.get("speech_segments", [])
        if not isinstance(speech_segments, list):
            raise ValueError("invalid project config")
        segment_asset_ids: set[int] = set()
        for segment in speech_segments:
            if not isinstance(segment, dict):
                raise ValueError("invalid project config")
            for key in ("overlay_asset_id", "insert_asset_id"):
                asset_id = segment.get(key)
                if asset_id is None:
                    continue
                if type(asset_id) is not int or asset_id <= 0:
                    raise ValueError("invalid reference")
                segment_asset_ids.add(asset_id)

        requested_ids = {
            request.voice_asset_id,
            request.avatar_asset_id,
            *scene_asset_ids,
            *segment_asset_ids,
        }
        if request.source_audio_asset_id is not None:
            requested_ids.add(request.source_audio_asset_id)
        result = await self.db.execute(
            select(Asset).where(
                Asset.id.in_(requested_ids),
                Asset.owner_user_id == self.owner_user_id,
                Asset.is_deleted.is_(False),
            )
        )
        assets = {asset.id: asset for asset in result.scalars()}
        voice_asset = assets.get(request.voice_asset_id)
        request_reference_text = (request.voice_reference_text or "").strip()
        voice_reference_text = request_reference_text or (
            (voice_asset.voice_reference_text or "").strip()
            if voice_asset is not None
            else ""
        )
        if (
            (
                request.source_audio_asset_id is not None
                and (
                    assets.get(request.source_audio_asset_id) is None
                    or assets[request.source_audio_asset_id].asset_type != AssetType.AUDIO
                )
            )
            or (request.source_audio_asset_id is None and not str(config.get("script", "")).strip())
            or voice_asset is None
            or voice_asset.asset_type != AssetType.AUDIO
            or voice_asset.asset_role != AssetRole.VOICE
            or not voice_reference_text
            or assets.get(request.avatar_asset_id) is None
            or assets[request.avatar_asset_id].asset_type != AssetType.VIDEO
            or assets[request.avatar_asset_id].asset_role != AssetRole.AVATAR
            or any(
                assets.get(asset_id) is None
                or assets[asset_id].asset_type not in {AssetType.IMAGE, AssetType.VIDEO}
                for asset_id in scene_asset_ids
            )
            or any(
                assets.get(asset_id) is None
                or assets[asset_id].asset_type not in {AssetType.IMAGE, AssetType.VIDEO}
                or assets[asset_id].status != AssetPreparationStatus.READY
                or assets[asset_id].project_id != project_id
                for asset_id in segment_asset_ids
            )
        ):
            raise ValueError("invalid reference")

        # Check that avatar and voice assets are ready
        avatar_asset = assets[request.avatar_asset_id]
        voice_asset = assets[request.voice_asset_id]
        if (
            avatar_asset.status != AssetPreparationStatus.READY
            or voice_asset.status != AssetPreparationStatus.READY
        ):
            raise AssetNotReadyError("avatar and voice assets must be ready")

        payload = request.model_dump(exclude_none=True, exclude={"idempotency_key"})
        payload["voice_reference_text"] = voice_reference_text
        payload["project_id"] = project_id
        for key in ("script", "speech_segments", "scenes"):
            if key in config:
                payload[key] = config[key]
        payload.update(visuals)
        for segment in payload.get("speech_segments", []):
            for field in ("overlay", "insert"):
                asset_id = segment.get(f"{field}_asset_id")
                if asset_id in assets:
                    segment[f"{field}_media_type"] = assets[asset_id].asset_type.value
        return await TaskDispatcher(self.db, self.owner_user_id).dispatch(
            capability="video_generation",
            payload=payload,
            project_id=project_id,
            asset_ids=tuple(requested_ids),
            idempotency_key=request.idempotency_key,
        )
