"""项目 API - 项目和句子管理"""
import json
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy import select
from datetime import datetime, timezone
from sqlalchemy.exc import IntegrityError

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.models.asset import Asset
from app.models.project import Project, Sentence, SentenceVersion
from app.models.task import Task
from app.schemas.project import (
    ProjectCreateRequest,
    ProjectResponse,
    SentenceCreateRequest,
    SentenceUpdateRequest,
    SentenceResponse,
    ProjectGenerateRequest,
    ProjectGenerateResponse,
    ProjectRewriteRequest,
    ProjectCopywritingRequest,
    ProjectUpdateRequest,
)
from app.projects.generation_service import GenerationService, AssetNotReadyError
from app.projects.visual_config import (
    InvalidProjectVisualError,
    sanitize_project_visuals,
)
from app.projects.copy_service import CopyService
from app.schemas.task import TaskResponse
from app.services.task_dispatcher import TaskDispatcher
from app.services.storage import get_storage_service
from app.services.generation_queue import QueueLimitError

router = APIRouter(prefix="/projects", tags=["projects"])


def _sanitize_visuals(config: dict, title: str) -> dict:
    try:
        visuals = sanitize_project_visuals(config)
    except InvalidProjectVisualError:
        raise HTTPException(status_code=400, detail="封面或字幕配置无效") from None
    for key in ("cover", "subtitle"):
        config.pop(key, None)
    config.update(visuals)
    cover_title = str(visuals.get("cover", {}).get("title") or "")
    if cover_title and cover_title != title:
        raise HTTPException(status_code=400, detail="封面标题必须与项目名称一致")
    return config


def _not_expired(value: datetime | None) -> bool:
    return value is not None and value > datetime.now(value.tzinfo or timezone.utc).replace(
        tzinfo=value.tzinfo
    )


async def get_user_project(
    project_id: int,
    current_user: User,
    db: AsyncSession
) -> Project:
    """获取当前用户拥有的项目，否则返回 404"""
    stmt = select(Project).where(
        Project.id == project_id,
        Project.owner_user_id == current_user.id
    )
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    return project


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    request: ProjectCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """创建项目"""
    config = _sanitize_visuals(request.config(), request.title)
    referenced_asset_ids = [
        config[key] for key in ("voice_asset_id", "avatar_asset_id")
        if config.get(key) is not None
    ]
    if referenced_asset_ids:
        if any(type(asset_id) is not int or asset_id <= 0 for asset_id in referenced_asset_ids):
            raise HTTPException(status_code=400, detail="资源 ID 必须是正整数")
        result = await db.execute(
            select(Asset.id).where(
                Asset.id.in_(referenced_asset_ids),
                Asset.owner_user_id == current_user.id,
                Asset.is_deleted.is_(False),
            )
        )
        owned_ids = set(result.scalars().all())
        if len(owned_ids) != len(set(referenced_asset_ids)):
            raise HTTPException(status_code=404, detail="资源不存在或无权访问")

    project = Project(
        owner_user_id=current_user.id,
        title=request.title,
        config_json=json.dumps(config, ensure_ascii=False, separators=(",", ":"))
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)

    return project


@router.get("", response_model=list[ProjectResponse])
async def list_projects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """列出当前用户的所有项目"""
    output_asset = aliased(Asset)
    stmt = (
        select(Project)
        .outerjoin(output_asset, output_asset.id == Project.output_asset_id)
        .where(Project.owner_user_id == current_user.id)
        .order_by(
            output_asset.created_at.desc().nullslast(),
            Project.created_at.desc(),
            Project.id.desc(),
        )
    )
    result = await db.execute(stmt)
    projects = result.scalars().all()
    output_ids = {project.output_asset_id for project in projects if project.output_asset_id is not None}
    covers: dict[int, str] = {}
    if output_ids:
        asset_result = await db.execute(
            select(Asset).where(
                Asset.id.in_(output_ids),
                Asset.owner_user_id == current_user.id,
                Asset.asset_role == "output",
                Asset.is_deleted.is_(False),
                Asset.preview_object_key.is_not(None),
            )
        )
        storage = get_storage_service()
        projects_by_asset = {
            project.output_asset_id: project for project in projects
            if project.output_asset_id is not None
        }
        for asset in asset_result.scalars():
            project = projects_by_asset.get(asset.id)
            preview_key = asset.preview_object_key
            if project and preview_key and _not_expired(project.output_expires_at):
                covers[project.id] = storage.generate_presigned_download_url(preview_key)
    task_result = await db.execute(
        select(Task)
        .where(
            Task.owner_user_id == current_user.id,
            Task.required_capability == "video_generation",
        )
        .order_by(Task.created_at.desc())
    )
    latest_tasks: dict[int, Task] = {}
    for task in task_result.scalars():
        try:
            project_id = json.loads(task.input_data).get("project_id")
        except (json.JSONDecodeError, AttributeError):
            continue
        if type(project_id) is int and project_id not in latest_tasks:
            latest_tasks[project_id] = task

    return [
        ProjectResponse.model_validate(project).model_copy(
            update={
                "task_status": latest_tasks[project.id].status,
                "task_progress": latest_tasks[project.id].progress,
                "cover_url": covers.get(project.id),
            }
        )
        if project.id in latest_tasks
        else ProjectResponse.model_validate(project).model_copy(update={"cover_url": covers.get(project.id)})
        for project in projects
    ]


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取项目详情"""
    project = await get_user_project(project_id, current_user, db)
    cover_url = None
    if project.output_asset_id and _not_expired(project.output_expires_at):
        asset = await db.scalar(select(Asset).where(
            Asset.id == project.output_asset_id,
            Asset.owner_user_id == current_user.id,
            Asset.asset_role == "output",
            Asset.is_deleted.is_(False),
            Asset.preview_object_key.is_not(None),
        ))
        if asset and asset.preview_object_key:
            cover_url = get_storage_service().generate_presigned_download_url(
                asset.preview_object_key
            )
    return ProjectResponse.model_validate(project).model_copy(update={"cover_url": cover_url})


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: int,
    request: ProjectUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update project metadata/config with optimistic concurrency."""
    project = await get_user_project(project_id, current_user, db)
    if project.config_version != request.config_version:
        raise HTTPException(status_code=409, detail="project config version conflict")

    if request.config_json is not None:
        config = _sanitize_visuals(
            json.loads(request.config_json),
            request.title if request.title is not None else project.title,
        )
        referenced_asset_ids = [
            config[key]
            for key in ("source_audio_asset_id", "voice_asset_id", "avatar_asset_id")
            if config.get(key) is not None
        ]
        if any(type(asset_id) is not int or asset_id <= 0 for asset_id in referenced_asset_ids):
            raise HTTPException(status_code=400, detail="asset IDs must be positive integers")
        if referenced_asset_ids:
            result = await db.execute(
                select(Asset.id).where(
                    Asset.id.in_(referenced_asset_ids),
                    Asset.owner_user_id == current_user.id,
                    Asset.is_deleted.is_(False),
                )
            )
            owned_ids = set(result.scalars().all())
            if owned_ids != set(referenced_asset_ids):
                raise HTTPException(status_code=404, detail="asset not found or inaccessible")
        project.config_json = json.dumps(
            config, ensure_ascii=False, separators=(",", ":")
        )

    if request.title is not None and request.config_json is None:
        current_config = json.loads(project.config_json)
        current_cover_title = str(current_config.get("cover", {}).get("title") or "")
        if current_cover_title and current_cover_title != request.title:
            raise HTTPException(status_code=400, detail="封面标题必须与项目名称一致")

    if request.title is not None:
        project.title = request.title

    project.config_version += 1
    await db.commit()
    await db.refresh(project)
    return project


@router.post(
    "/{project_id}/rewrite",
    response_model=TaskResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def rewrite_project(
    project_id: int,
    request: ProjectRewriteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Queue an owner-scoped AI rewrite task."""
    await get_user_project(project_id, current_user, db)
    dispatcher = TaskDispatcher(db=db, owner_user_id=current_user.id)
    return await CopyService(dispatcher).rewrite_project(
        project_id,
        request.text,
        request.style_prompt,
    )


@router.post(
    "/{project_id}/copywriting",
    response_model=TaskResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_copywriting(
    project_id: int,
    request: ProjectCopywritingRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Queue an owner-scoped structured marketing copy task."""
    await get_user_project(project_id, current_user, db)
    dispatcher = TaskDispatcher(db=db, owner_user_id=current_user.id)
    return await CopyService(dispatcher).generate_copywriting(
        project_id,
        template=request.template,
        max_length=request.max_length,
        product_name=request.product_name,
        selling_points=request.selling_points,
        target_audience=request.target_audience,
        promotion=request.promotion,
        persona_style=request.persona_style,
    )


@router.post(
    "/{project_id}/generate",
    response_model=ProjectGenerateResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_project(
    project_id: int,
    request: ProjectGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        task = await GenerationService(db, current_user.id).dispatch(project_id, request)
    except AssetNotReadyError:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"code": "ASSET_NOT_READY", "message": "数字人或声音资源尚未准备完成"}
        )
    except QueueLimitError as exc:
        message = {
            "USER_QUEUE_LIMIT": "当前账号已有 2 个未完成生成任务",
            "QUEUE_FULL": "生成队列已满，请稍后重试",
        }[exc.code]
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"code": exc.code, "message": message},
        )
    except InvalidProjectVisualError:
        raise HTTPException(status_code=400, detail="封面或字幕配置无效") from None
    except ValueError:
        raise HTTPException(status_code=404, detail="项目或资源不存在") from None

    return ProjectGenerateResponse(
        task_id=task.id,
        project_id=project_id,
        status=task.status,
        required_capability=task.required_capability or "video_generation",
    )


@router.post("/{project_id}/sentences", response_model=SentenceResponse, status_code=status.HTTP_201_CREATED)
async def create_sentence(
    project_id: int,
    request: SentenceCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """在项目中创建句子"""
    # 验证项目所有权
    project = await get_user_project(project_id, current_user, db)

    # 创建句子
    sentence = Sentence(
        project_id=project.id,
        text=request.text,
        emotion=request.emotion,
        position=request.position
    )
    db.add(sentence)
    try:
        await db.flush()
        db.add(SentenceVersion(
            sentence_id=sentence.id,
            version=sentence.text_version,
            text=sentence.text,
            emotion=sentence.emotion
        ))
        await db.commit()
        await db.refresh(sentence)
    except IntegrityError as e:
        await db.rollback()
        if "uq_sentence_project_position" in str(e):
            raise HTTPException(
                status_code=400,
                detail=f"该位置已存在句子"
            )
        raise HTTPException(status_code=400, detail="创建句子失败")

    return sentence


@router.get("/{project_id}/sentences", response_model=list[SentenceResponse])
async def list_sentences(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """列出项目的所有句子（按 position 排序）"""
    # 验证项目所有权
    project = await get_user_project(project_id, current_user, db)

    stmt = select(Sentence).where(
        Sentence.project_id == project.id
    ).order_by(Sentence.position)

    result = await db.execute(stmt)
    sentences = result.scalars().all()

    return sentences


@router.get("/{project_id}/sentences/{sentence_id}", response_model=SentenceResponse)
async def get_sentence(
    project_id: int,
    sentence_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取句子详情"""
    # 验证项目所有权
    project = await get_user_project(project_id, current_user, db)

    stmt = select(Sentence).where(
        Sentence.id == sentence_id,
        Sentence.project_id == project.id
    )
    result = await db.execute(stmt)
    sentence = result.scalar_one_or_none()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    return sentence


@router.patch("/{project_id}/sentences/{sentence_id}", response_model=SentenceResponse)
async def update_sentence(
    project_id: int,
    sentence_id: int,
    request: SentenceUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """更新句子文本和情绪，递增版本并重置下游版本"""
    # 验证项目所有权
    project = await get_user_project(project_id, current_user, db)

    stmt = select(Sentence).where(
        Sentence.id == sentence_id,
        Sentence.project_id == project.id
    )
    result = await db.execute(stmt)
    sentence = result.scalar_one_or_none()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    # 使用 activate_text 方法更新
    emotion = request.emotion if request.emotion is not None else sentence.emotion
    sentence.activate_text(request.text, emotion)

    # 创建版本记录
    version = SentenceVersion(
        sentence_id=sentence.id,
        version=sentence.text_version,
        text=sentence.text,
        emotion=sentence.emotion
    )
    db.add(version)

    await db.commit()
    await db.refresh(sentence)

    return sentence
