"""Redis 客户端管理"""
from redis.asyncio import Redis, from_url
import logging

logger = logging.getLogger(__name__)

# 全局 Redis 连接
_redis_client: Redis | None = None


async def init_redis(redis_url: str) -> None:
    """初始化 Redis 连接"""
    global _redis_client
    _redis_client = await from_url(redis_url, decode_responses=True)
    logger.info("已连接到 Redis")


async def close_redis() -> None:
    """关闭 Redis 连接"""
    global _redis_client
    if _redis_client:
        await _redis_client.aclose()
        _redis_client = None
        logger.info("已断开 Redis 连接")


def get_redis() -> Redis:
    """依赖注入：Redis 客户端"""
    if _redis_client is None:
        raise RuntimeError("Redis 未初始化")
    return _redis_client
