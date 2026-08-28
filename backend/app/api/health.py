"""健康检查端点"""
from fastapi import APIRouter, Depends, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis
from pydantic import BaseModel

from app.db.session import get_db
from app.db.redis import get_redis

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """健康检查响应"""
    status: str
    database: str
    redis: str


@router.get("/health/live", status_code=status.HTTP_200_OK)
async def liveness():
    """存活检查 - 进程运行即可"""
    return {"status": "alive"}


@router.get("/health/ready", response_model=HealthResponse)
async def readiness(
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis)
):
    """就绪检查 - 数据库和 Redis 必须可用"""
    from fastapi.responses import JSONResponse

    db_status = "unknown"
    redis_status = "unknown"

    # 检查数据库
    try:
        await db.execute(text("SELECT 1"))
        db_status = "ready"
    except Exception:
        db_status = "unavailable"

    # 检查 Redis
    try:
        await redis.ping()
        redis_status = "ready"
    except Exception:
        redis_status = "unavailable"

    # 任一组件不可用则返回 503
    overall = "ready" if db_status == "ready" and redis_status == "ready" else "unavailable"
    status_code = status.HTTP_200_OK if overall == "ready" else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=status_code,
        content={
            "status": overall,
            "database": db_status,
            "redis": redis_status
        }
    )
