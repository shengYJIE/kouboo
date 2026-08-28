"""健康检查测试"""
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock
from fastapi import FastAPI

from app.main import create_app
from app.db.session import get_db
from app.db.redis import get_redis


@pytest.fixture
def test_app():
    """测试应用实例（禁用 lifespan）"""
    app = FastAPI(title="Test")
    from app.api.health import router
    app.include_router(router)
    return app


@pytest.fixture
async def client(test_app):
    """测试 HTTP 客户端"""
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.mark.asyncio
async def test_liveness_always_succeeds(client):
    """存活检查始终成功"""
    response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


@pytest.mark.asyncio
async def test_readiness_success_when_all_ready(client, test_app):
    """所有组件就绪时返回 200"""
    async def mock_db():
        mock = AsyncMock()
        yield mock

    def mock_redis():
        mock = MagicMock()
        mock.ping = AsyncMock(return_value=True)
        return mock

    test_app.dependency_overrides[get_db] = mock_db
    test_app.dependency_overrides[get_redis] = mock_redis

    response = await client.get("/health/ready")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["database"] == "ready"
    assert data["redis"] == "ready"


@pytest.mark.asyncio
async def test_readiness_fails_when_database_unavailable(client, test_app):
    """数据库不可用时返回 503"""
    async def mock_db_fail():
        mock = AsyncMock()
        mock.execute = AsyncMock(side_effect=Exception("DB failed"))
        yield mock

    def mock_redis():
        mock = MagicMock()
        mock.ping = AsyncMock(return_value=True)
        return mock

    test_app.dependency_overrides[get_db] = mock_db_fail
    test_app.dependency_overrides[get_redis] = mock_redis

    response = await client.get("/health/ready")

    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "unavailable"
    assert data["database"] == "unavailable"
    assert data["redis"] == "ready"


@pytest.mark.asyncio
async def test_readiness_fails_when_redis_unavailable(client, test_app):
    """Redis 不可用时返回 503"""
    async def mock_db():
        mock = AsyncMock()
        yield mock

    def mock_redis_fail():
        mock = MagicMock()
        mock.ping = AsyncMock(side_effect=Exception("Redis failed"))
        return mock

    test_app.dependency_overrides[get_db] = mock_db
    test_app.dependency_overrides[get_redis] = mock_redis_fail

    response = await client.get("/health/ready")

    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "unavailable"
    assert data["database"] == "ready"
    assert data["redis"] == "unavailable"


@pytest.mark.asyncio
async def test_request_id_middleware_adds_header(test_app):
    """request_id 中间件添加 X-Request-ID 响应头"""
    # 为这个测试创建完整的应用（包含中间件）
    from app.main import create_app
    full_app = create_app()

    transport = ASGITransport(app=full_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/health/live")

    assert "X-Request-ID" in response.headers
    assert len(response.headers["X-Request-ID"]) == 36  # UUID 长度
