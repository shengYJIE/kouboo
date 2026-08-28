"""FastAPI 应用工厂"""
import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
import logging

from app.config import get_settings
from app.db.redis import init_redis, close_redis
from app.api.health import router as health_router
from app.api.auth import router as auth_router
from app.api.assets import router as assets_router
from app.api.tasks import router as tasks_router
from app.api.worker import router as worker_router
from app.api.scripts import router as scripts_router
from app.api.projects import router as projects_router
from app.imports.routes import router as imports_router

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    settings = get_settings()

    # 启动：连接 Redis
    await init_redis(str(settings.redis_url))

    yield

    # 关闭：断开 Redis
    await close_redis()


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例"""
    settings = get_settings()

    app = FastAPI(
        title="Kouboo API",
        description="智能口播数字人后端服务",
        version="0.1.0",
        debug=settings.debug,
        lifespan=lifespan,
    )

    # 中间件：request_id
    @app.middleware("http")
    async def add_request_id(request: Request, call_next):
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    # 注册路由
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(assets_router)
    app.include_router(tasks_router)
    app.include_router(worker_router)
    app.include_router(scripts_router)
    app.include_router(projects_router)
    app.include_router(imports_router)

    return app


# 应用实例
app = create_app()
