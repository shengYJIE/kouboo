"""Asset API - 资源上传与管理"""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import and_, func, or_, select
from uuid import uuid4

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.models.asset import Asset, AssetRole, AssetType
from app.models.project import Project
from app.schemas.asset import (
    AssetCreateRequest,
    AssetCreateResponse,
    AssetResponse,
    AssetDownloadResponse,
    AssetPrepareRequest,
    AssetPrepareResponse,
)
from app.services.storage import get_storage_service
from app.services.ssrf_guard import validate_url_for_import

router = APIRouter(prefix="/assets", tags=["assets"])
LIBRARY_ROLES = (AssetRole.VOICE, AssetRole.AVATAR, AssetRole.MATERIAL)


async def _next_library_sequence(
    db: AsyncSession,
    user_id: int,
    role: AssetRole,
) -> int:
    await db.scalar(select(User.id).where(User.id == user_id).with_for_update())
    current = await db.scalar(
        select(func.max(Asset.library_sequence)).where(
            Asset.owner_user_id == user_id,
            Asset.asset_role == role,
        )
    )
    return (current or 0) + 1


@router.post("", response_model=AssetCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_asset_upload_url(
    request: AssetCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """创建资源并生成预签名上传 URL"""
    storage = get_storage_service()

    if request.temporary:
        project = await db.scalar(
            select(Project).where(
                Project.id == request.project_id,
                Project.owner_user_id == current_user.id,
            )
        )
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="项目不存在")

    # 生成唯一的 S3 键（UUID + 原始文件名）
    unique_filename = f"{uuid4()}_{request.filename}"
    s3_key = storage.get_user_asset_key(
        current_user.id,
        request.asset_type.value,
        unique_filename
    )

    # 创建 Asset 记录
    # Avatar/voice assets start in processing state with uploading phase
    from app.models.asset import AssetPreparationStatus
    if request.asset_role in (AssetRole.AVATAR, AssetRole.VOICE):
        initial_status = AssetPreparationStatus.PROCESSING
        initial_validation = {"phase": "uploading"}
    else:
        initial_status = AssetPreparationStatus.READY
        initial_validation = None

    library_sequence = (
        await _next_library_sequence(db, current_user.id, request.asset_role)
        if not request.temporary and request.asset_role in LIBRARY_ROLES
        else None
    )
    asset = Asset(
        owner_user_id=current_user.id,
        project_id=request.project_id,
        is_temporary=request.temporary,
        asset_type=request.asset_type,
        asset_role=request.asset_role,
        library_sequence=library_sequence,
        filename=request.filename,
        s3_key=s3_key,
        mime_type=request.mime_type,
        size_bytes=request.size_bytes,
        status=initial_status,
        validation_result=initial_validation,
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)

    # 生成预签名上传 URL
    upload_url = storage.generate_presigned_upload_url(
        s3_key,
        request.mime_type
    )

    return AssetCreateResponse(
        asset_id=asset.id,
        upload_url=upload_url
    )


@router.get("", response_model=list[AssetResponse])
async def list_assets(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List the current user's active assets."""
    library_filter = or_(
        and_(
            Asset.is_temporary.is_(False),
            Asset.asset_role.in_(LIBRARY_ROLES),
        ),
        and_(
            Asset.is_temporary.is_(True),
            Asset.asset_role == AssetRole.SOURCE,
            Asset.asset_type == AssetType.VIDEO,
        ),
    )
    result = await db.execute(
        select(Asset).where(
            Asset.owner_user_id == current_user.id,
            Asset.is_deleted.is_(False),
            library_filter,
        ).order_by(Asset.created_at.desc(), Asset.id.desc())
    )
    storage = get_storage_service()
    return [AssetResponse.from_asset(asset, storage) for asset in result.scalars().all()]


@router.get("/{asset_id}", response_model=AssetResponse)
async def get_asset(
    asset_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取资源信息（用户隔离）"""
    result = await db.execute(
        select(Asset).where(
            Asset.id == asset_id,
            Asset.owner_user_id == current_user.id,
            Asset.is_deleted.is_(False),
        )
    )
    asset = result.scalar_one_or_none()
    if not asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="资源不存在"
        )
    storage = get_storage_service()
    return AssetResponse.from_asset(asset, storage)


@router.get("/{asset_id}/download", response_model=AssetDownloadResponse)
async def get_asset_download_url(
    asset_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """生成资源下载 URL（用户隔离）"""
    result = await db.execute(
        select(Asset).where(
            Asset.id == asset_id,
            Asset.owner_user_id == current_user.id,
            Asset.is_deleted == False
        )
    )
    asset = result.scalar_one_or_none()
    if not asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="资源不存在"
        )

    storage = get_storage_service()
    download_url = storage.generate_presigned_download_url(asset.s3_key)

    return AssetDownloadResponse(download_url=download_url)


@router.get("/{asset_id}/content")
async def stream_asset_content(
    asset_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Stream private asset bytes through the authenticated API."""
    result = await db.execute(
        select(Asset).where(
            Asset.id == asset_id,
            Asset.owner_user_id == current_user.id,
            Asset.is_deleted.is_(False),
        )
    )
    asset = result.scalar_one_or_none()
    if not asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="资源不存在",
        )

    obj = get_storage_service().get_object(asset.s3_key)
    body = obj["Body"]

    def chunks():
        try:
            while chunk := body.read(1024 * 1024):
                yield chunk
        finally:
            body.close()

    headers = {
        "Content-Disposition": f'attachment; filename="kouboo-{asset.id}.mp4"',
    }
    content_length = obj.get("ContentLength")
    if content_length is not None:
        headers["Content-Length"] = str(content_length)
    return StreamingResponse(
        chunks(),
        media_type=asset.mime_type or "application/octet-stream",
        headers=headers,
    )


@router.delete("/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_asset(
    asset_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """软删除资源（用户隔离）"""
    result = await db.execute(
        select(Asset).where(
            Asset.id == asset_id,
            Asset.owner_user_id == current_user.id,
            Asset.is_deleted == False
        )
    )
    asset = result.scalar_one_or_none()
    if not asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="资源不存在"
        )

    asset.is_deleted = True
    await db.commit()


@router.post(
    "/{asset_id}/prepare",
    response_model=AssetPrepareResponse,
    response_model_exclude_none=True,
)
async def prepare_asset(
    asset_id: int,
    request: AssetPrepareRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> AssetPrepareResponse | JSONResponse:
    """准备数字人或声音资源进行质检"""
    from app.assets.preparation_service import prepare_asset as prepare_asset_service
    from app.assets.preparation_service import AssetPreparationError
    from app.models.asset import AssetPreparationStatus

    # Load asset with user isolation
    result = await db.execute(
        select(Asset)
        .where(
            Asset.id == asset_id,
            Asset.owner_user_id == current_user.id,
            Asset.is_deleted.is_(False),
        )
        .with_for_update()
    )
    asset = result.scalar_one_or_none()
    if not asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="资源不存在"
        )

    # Treat missing body as empty request
    if request is None:
        request = AssetPrepareRequest()

    try:
        task = await prepare_asset_service(
            db,
            asset=asset,
            owner_user_id=current_user.id,
            voice_reference_text=request.voice_reference_text,
        )
    except AssetPreparationError as e:
        await db.rollback()
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"code": e.code, "message": e.message, "retryable": e.retryable}
        )
    except Exception:
        await db.rollback()
        raise

    await db.commit()
    await db.refresh(asset)

    # If already ready, return 200 without task_id
    if asset.status == AssetPreparationStatus.READY:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "asset_id": asset.id,
                "status": asset.status.value,
            }
        )

    # If queued, return 202 with existing or new task_id
    if asset.status == AssetPreparationStatus.PROCESSING:
        phase_data = asset.validation_result or {}
        existing_task_id = phase_data.get("task_id")
        if task is None and existing_task_id:
            # Was already queued, return existing task
            return JSONResponse(
                status_code=status.HTTP_202_ACCEPTED,
                content={
                    "asset_id": asset.id,
                    "status": asset.status.value,
                    "task_id": existing_task_id,
                }
            )
        elif task:
            # New task created
            return JSONResponse(
                status_code=status.HTTP_202_ACCEPTED,
                content={
                    "asset_id": asset.id,
                    "status": asset.status.value,
                    "task_id": task.id,
                }
            )

    # Fallback (should not reach here in normal flow)
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="资源准备状态异常"
    )
