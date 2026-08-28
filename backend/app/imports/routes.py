"""导入 API 路由"""
import logging
import subprocess
from time import perf_counter
import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import SQLAlchemyError
from pydantic import BaseModel, Field
from typing import Optional

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.imports.douyin.service import DouyinImportService, ImportError
from app.imports.media import (
    prepare_douyin_import,
    prepare_remote_douyin_import,
    prepare_uploaded_asset,
)
from app.services.ssrf_guard import UnsafeURL


router = APIRouter(prefix="/imports", tags=["imports"])
logger = logging.getLogger(__name__)


class DouyinImportRequest(BaseModel):
    """抖音导入请求"""
    share_text: str = Field(..., description="分享文本或链接")

    transcript_only: bool = False


class DouyinImportResponse(BaseModel):
    """抖音导入响应"""
    video_id: str
    title: str
    video_url: str
    cover_url: Optional[str]
    description: Optional[str]
    author: Optional[str]
    duration: float
    channel_used: str
    project_id: int
    video_asset_id: int | None
    source_audio_asset_id: int | None
    transcription_task_id: int


class AssetPrepareResponse(BaseModel):
    project_id: int
    video_asset_id: int | None
    source_audio_asset_id: int
    transcription_task_id: int


@router.post(
    "/assets/{asset_id}/prepare",
    response_model=AssetPrepareResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def prepare_uploaded_source(
    asset_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        prepared = await prepare_uploaded_asset(
            asset_id=asset_id,
            owner_user_id=current_user.id,
            db=db,
        )
        assert prepared.source_audio_asset_id is not None
        return AssetPrepareResponse(
            project_id=prepared.project_id,
            video_asset_id=prepared.video_asset_id,
            source_audio_asset_id=prepared.source_audio_asset_id,
            transcription_task_id=prepared.transcription_task_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="资源不存在") from None
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except (subprocess.SubprocessError, RuntimeError, OSError) as error:
        raise HTTPException(
            status_code=502,
            detail={"code": "MEDIA_PREPARE_FAILED", "message": str(error)},
        ) from None


@router.post(
    "/douyin",
    response_model=DouyinImportResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def import_from_douyin(
    request: DouyinImportRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    从抖音分享链接导入视频

    - 支持长链接和短链接
    - 自动切换主解析器和 yt-dlp 备用通道
    - 提供详细的错误信息
    """
    from app.imports.douyin.url_policy import extract_url_from_share_text

    # 从分享文本中提取 URL
    url = extract_url_from_share_text(request.share_text)
    if not url:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "NO_URL_FOUND",
                "message": "未在文本中找到有效的 URL",
                "suggestion": "请粘贴抖音分享链接，或直接上传视频文件"
            }
        )

    # 导入服务
    service = DouyinImportService()

    try:
        parse_started = perf_counter()
        result = await service.import_from_url(url)
        parse_ms = round((perf_counter() - parse_started) * 1000)
        if request.transcript_only:
            prepared = await prepare_remote_douyin_import(
                result=result,
                owner_user_id=current_user.id,
                db=db,
                parse_ms=parse_ms,
            )
        else:
            prepared = await prepare_douyin_import(
                result=result,
                owner_user_id=current_user.id,
                db=db,
            )
            assert prepared.video_asset_id is not None

        return DouyinImportResponse(
            video_id=result.video_id,
            title=result.title,
            video_url=result.video_url,
            cover_url=result.cover_url,
            description=result.description,
            author=result.author,
            duration=result.duration,
            channel_used=result.channel_used,
            project_id=prepared.project_id,
            video_asset_id=prepared.video_asset_id,
            source_audio_asset_id=prepared.source_audio_asset_id,
            transcription_task_id=prepared.transcription_task_id,
        )

    except ImportError as e:
        # 根据错误类型返回不同的 HTTP 状态码
        if e.code == "SSRF_BLOCKED":
            status_code = 403
        elif e.code in ["VIDEO_NOT_FOUND", "VIDEO_PRIVATE"]:
            status_code = 404
        elif e.code == "COOKIES_REQUIRED":
            status_code = 424
        elif e.code in ["TIMEOUT", "NETWORK_ERROR"]:
            status_code = 504
        else:
            status_code = 502

        raise HTTPException(
            status_code=status_code,
            detail={
                "code": e.code,
                "message": e.message,
                "retryable": e.retryable,
                "suggestion": "建议：直接上传视频文件" if e.code == "VIDEO_PRIVATE" else None
            }
        )

    except UnsafeURL as e:
        raise HTTPException(
            status_code=403,
            detail={"code": "SSRF_BLOCKED", "message": str(e)},
        )

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_INPUT",
                "message": str(e)
            }
        )

    except SQLAlchemyError as error:
        logger.error(
            "Douyin import persistence failed: %s",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=502,
            detail={
                "code": "IMPORT_PERSIST_FAILED",
                "message": "抖音素材已解析，但项目保存失败",
                "retryable": False,
            },
        ) from None

    except (httpx.HTTPError, subprocess.SubprocessError, RuntimeError) as e:
        raise HTTPException(
            status_code=502,
            detail={"code": "MEDIA_PREPARE_FAILED", "message": str(e)},
        )
