"""Script API - 脚本管理与视频生成"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import json

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.models.script import Script
from app.models.task import Task, TaskStatus, TaskType
from app.schemas.script import (
    ScriptCreateRequest,
    ScriptUpdateRequest,
    ScriptResponse,
    ScriptGenerateVideoRequest
)
from app.schemas.task import TaskResponse

router = APIRouter(prefix="/scripts", tags=["scripts"])


@router.post("", response_model=ScriptResponse, status_code=status.HTTP_201_CREATED)
async def create_script(
    request: ScriptCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """创建脚本"""
    script = Script(
        owner_user_id=current_user.id,
        title=request.title,
        content=request.content,
        voice_id=request.voice_id,
        avatar_asset_id=request.avatar_asset_id
    )
    db.add(script)
    await db.commit()
    await db.refresh(script)
    return script


@router.get("/{script_id}", response_model=ScriptResponse)
async def get_script(
    script_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """获取脚本详情（用户隔离）"""
    result = await db.execute(
        select(Script).where(
            Script.id == script_id,
            Script.owner_user_id == current_user.id
        )
    )
    script = result.scalar_one_or_none()
    if not script:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="脚本不存在"
        )
    return script


@router.get("", response_model=list[ScriptResponse])
async def list_scripts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = 50,
    offset: int = 0
):
    """获取脚本列表（用户隔离）"""
    result = await db.execute(
        select(Script)
        .where(Script.owner_user_id == current_user.id)
        .order_by(Script.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    scripts = result.scalars().all()
    return scripts


@router.put("/{script_id}", response_model=ScriptResponse)
async def update_script(
    script_id: int,
    request: ScriptUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """更新脚本（用户隔离）"""
    result = await db.execute(
        select(Script).where(
            Script.id == script_id,
            Script.owner_user_id == current_user.id
        )
    )
    script = result.scalar_one_or_none()
    if not script:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="脚本不存在"
        )

    # 更新字段
    if request.title is not None:
        script.title = request.title
    if request.content is not None:
        script.content = request.content
    if request.voice_id is not None:
        script.voice_id = request.voice_id
    if request.avatar_asset_id is not None:
        script.avatar_asset_id = request.avatar_asset_id

    await db.commit()
    await db.refresh(script)
    return script


@router.delete("/{script_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_script(
    script_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """删除脚本（用户隔离）"""
    result = await db.execute(
        select(Script).where(
            Script.id == script_id,
            Script.owner_user_id == current_user.id
        )
    )
    script = result.scalar_one_or_none()
    if not script:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="脚本不存在"
        )

    await db.delete(script)
    await db.commit()


@router.post("/{script_id}/generate", response_model=TaskResponse)
async def generate_video(
    script_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """根据脚本生成视频（创建任务）"""
    result = await db.execute(
        select(Script).where(
            Script.id == script_id,
            Script.owner_user_id == current_user.id
        )
    )
    script = result.scalar_one_or_none()
    if not script:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="脚本不存在"
        )

    # 创建视频生成任务
    task = Task(
        owner_user_id=current_user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PENDING,
        input_data=json.dumps({
            "script_id": script.id,
            "script_content": script.content,
            "voice_id": script.voice_id,
            "avatar_asset_id": script.avatar_asset_id
        })
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task
