"""Asset preparation service - dispatch and settle avatar/voice checks."""
import json
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset, AssetRole, AssetType, AssetPreparationStatus
from app.models.task import Task, TaskStatus
from app.services.task_dispatcher import TaskDispatcher


class AssetPreparationError(Exception):
    """Base exception for asset preparation errors."""
    def __init__(self, code: str, message: str, retryable: bool = False):
        self.code = code
        self.message = message
        self.retryable = retryable
        super().__init__(message)


_PUBLIC_VALIDATION_FIELDS = {
    "phase", "valid", "quality", "duration", "duration_seconds", "width",
    "height", "resolution", "fps", "total_frames", "sample_rate", "channels",
    "has_clipping", "has_noise", "has_silence", "has_multiple_speakers",
    "snr_db", "volume_db", "noise_db", "silence_ratio", "clipping_ratio",
    "has_speech", "has_face", "face_count", "is_blurry", "blur_score",
    "has_audio", "error_code", "error_message", "suggestions",
}

_ABSOLUTE_PATH_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])[A-Za-z]:[\\/]|\\\\[^\\/\s]+[\\/]|(?<![\w/])/(?![/\s]))"
)


def _safe_public_text(value: str) -> str | None:
    text = " ".join(value.split())[:500]
    lowered = text.casefold()
    if _ABSOLUTE_PATH_RE.search(text) or any(
        marker in lowered for marker in ("traceback", "file \"", "users/")
    ):
        return None
    return text or None


def sanitize_validation_result(value: object) -> dict:
    """Keep only bounded, user-facing quality fields from Worker output."""
    if not isinstance(value, dict):
        return {}
    sanitized: dict = {}
    for key, item in value.items():
        if key not in _PUBLIC_VALIDATION_FIELDS:
            continue
        if isinstance(item, str):
            safe_text = _safe_public_text(item)
            if safe_text is not None:
                sanitized[key] = safe_text
        elif isinstance(item, list) and key == "suggestions":
            sanitized[key] = [
                safe
                for suggestion in item[:10]
                if isinstance(suggestion, str)
                if (safe := _safe_public_text(suggestion)) is not None
            ]
        elif item is None or type(item) in (bool, int, float):
            sanitized[key] = item
    return sanitized


def _preparation_reference(task: Task) -> tuple[str, int] | None:
    try:
        payload = json.loads(task.input_data)
    except (TypeError, json.JSONDecodeError):
        return None
    operation = payload.get("operation")
    asset_id = payload.get("asset_id")
    if operation not in ("avatar_prepare", "voice_prepare", "material_preview") or type(asset_id) is not int:
        return None
    return operation, asset_id


async def current_preparation_asset(
    db: AsyncSession,
    task: Task,
) -> tuple[Asset, str] | None:
    """Lock and return the Asset only when it still references this task."""
    reference = _preparation_reference(task)
    if reference is None:
        return None
    operation, asset_id = reference
    asset = await db.scalar(
        select(Asset)
        .where(
            Asset.id == asset_id,
            Asset.owner_user_id == task.owner_user_id,
            Asset.is_deleted.is_(False),
        )
        .with_for_update()
    )
    if asset is None or asset.status != AssetPreparationStatus.PROCESSING:
        return None
    state = asset.validation_result or {}
    if state.get("phase") != "queued" or state.get("task_id") != task.id:
        return None
    expected = {
        "avatar_prepare": (AssetRole.AVATAR, AssetType.VIDEO),
        "voice_prepare": (AssetRole.VOICE, AssetType.AUDIO),
        "material_preview": (AssetRole.MATERIAL, AssetType.VIDEO),
    }[operation]
    if (asset.asset_role, asset.asset_type) != expected:
        return None
    return asset, operation


async def fail_current_preparation_asset(
    db: AsyncSession,
    task: Task,
    *,
    error_code: str,
    error_message: str,
) -> bool:
    current = await current_preparation_asset(db, task)
    if current is None:
        return False
    asset, operation = current
    asset.status = (
        AssetPreparationStatus.READY
        if operation == "material_preview"
        else AssetPreparationStatus.FAILED
    )
    asset.validation_result = {
        "error_code": error_code,
        "error_message": error_message,
    }
    asset.preview_object_key = None
    return True


async def prepare_asset(
    db: AsyncSession,
    *,
    asset: Asset,
    owner_user_id: int,
    voice_reference_text: str | None,
) -> Task | None:
    """Prepare an avatar or voice asset for generation use.

    Returns:
        Task if a new task was created, None if asset is already ready or queued.

    Raises:
        AssetPreparationError: If the asset cannot be prepared.
    """
    # Verify ownership
    if asset.owner_user_id != owner_user_id or asset.is_deleted:
        raise LookupError("asset not found")

    # Validate asset role and type match
    if asset.asset_role == AssetRole.AVATAR and asset.asset_type != AssetType.VIDEO:
        raise AssetPreparationError(
            code="INVALID_ASSET_TYPE",
            message="数字人资源必须是视频类型",
            retryable=False,
        )

    if asset.asset_role == AssetRole.VOICE and asset.asset_type != AssetType.AUDIO:
        raise AssetPreparationError(
            code="INVALID_ASSET_TYPE",
            message="声音资源必须是音频类型",
            retryable=False,
        )

    is_material_preview = (
        asset.asset_role == AssetRole.MATERIAL
        and asset.asset_type == AssetType.VIDEO
    )

    # Only avatar, voice and video material assets are preparable.
    if asset.asset_role not in {AssetRole.AVATAR, AssetRole.VOICE} and not is_material_preview:
        raise AssetPreparationError(
            code="INVALID_ASSET_ROLE",
            message="资源类型不支持准备",
            retryable=False,
        )

    # If already queued, return None (caller should return existing task_id)
    phase = (asset.validation_result or {}).get("phase")
    if asset.status == AssetPreparationStatus.PROCESSING and phase == "queued":
        state = asset.validation_result or {}
        task_id = state.get("task_id")
        if type(task_id) is int:
            existing = await db.scalar(
                select(Task).where(
                    Task.id == task_id,
                    Task.owner_user_id == owner_user_id,
                    Task.status.in_((TaskStatus.PENDING, TaskStatus.PROCESSING)),
                )
            )
            if existing is not None:
                return None

    # Ready video assets without a preview need one explicit preparation pass.
    needs_preview = (
        asset.asset_role in {AssetRole.AVATAR, AssetRole.MATERIAL}
        and not asset.preview_object_key
    )
    if asset.status == AssetPreparationStatus.READY and not needs_preview:
        return None

    # Set asset to processing state
    asset.status = AssetPreparationStatus.PROCESSING
    asset.validation_result = None

    # Dispatch task with appropriate capability and operation
    capability = "tts" if asset.asset_role == AssetRole.VOICE else "avatar"
    operation = {
        AssetRole.AVATAR: "avatar_prepare",
        AssetRole.VOICE: "voice_prepare",
        AssetRole.MATERIAL: "material_preview",
    }[asset.asset_role]

    payload = {
        "operation": operation,
        "asset_id": asset.id,
        "owner_user_id": owner_user_id,
    }

    task = await TaskDispatcher(db, owner_user_id).dispatch(
        capability=capability,
        payload=payload,
        asset_ids=(asset.id,),
        commit=False,
    )

    # Update asset with queued phase and task reference
    asset.validation_result = {"phase": "queued", "task_id": task.id}

    return task
