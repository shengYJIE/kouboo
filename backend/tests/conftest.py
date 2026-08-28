"""测试配置和 fixtures"""
import os

# CRITICAL: Set test environment BEFORE any app.* imports
os.environ.update({
    "ENVIRONMENT": "development",
    "DEBUG": "true",
    "DATABASE_URL": "postgresql://test:test@localhost/test_db",
    "REDIS_URL": "redis://localhost:6379/15",
    "SECRET_KEY": "test_secret_key_at_least_32_chars_long_enough",
    "GPU_WORKER_TOKEN": "test_gpu_worker_token_distinct_32chars",
    "S3_ENDPOINT": "http://localhost:9000",
    "S3_ACCESS_KEY": "minioadmin",
    "S3_SECRET_KEY": "minioadmin",
    "S3_BUCKET": "test-bucket",
})

import pytest
from contextlib import asynccontextmanager
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.config import clear_settings_cache
from app.main import create_app
from app.db.session import get_db
from app.db.base import Base
from app.models import User, RefreshToken, Worker  # 显式导入所有模型
from app.services.token import create_access_token
from app.config import get_settings

# Clear any cached settings from imports
clear_settings_cache()


class FakeRedis:
    """Minimal async fake Redis for login rate limit tests."""

    def __init__(self):
        self._data = {}
        self._ttl = {}
        self._incr_should_fail = False
        self._expire_should_fail = False

    async def ping(self):
        return True

    async def incr(self, key: str) -> int:
        if self._incr_should_fail:
            raise RuntimeError("fake Redis incr failure")
        self._data[key] = self._data.get(key, 0) + 1
        return self._data[key]

    async def expire(self, key: str, seconds: int) -> bool:
        if self._expire_should_fail:
            raise RuntimeError("fake Redis expire failure")
        if key in self._data:
            self._ttl[key] = seconds
            return True
        return False

    async def ttl(self, key: str) -> int:
        """Return TTL: positive if set, -1 if key exists with no expiry, -2 if key missing."""
        if key in self._ttl:
            return self._ttl[key]
        if key in self._data:
            return -1
        return -2

    def inject_incr_failure(self, should_fail: bool = True):
        """Test hook to inject incr failures."""
        self._incr_should_fail = should_fail

    def inject_expire_failure(self, should_fail: bool = True):
        """Test hook to inject expire failures."""
        self._expire_should_fail = should_fail


@pytest.fixture
async def engine(tmp_path):
    """测试数据库引擎（文件数据库允许真实并发连接）"""
    database = tmp_path / "test.db"
    test_engine = create_async_engine(
        f"sqlite+aiosqlite:///{database.as_posix()}",
        connect_args={"timeout": 5},
    )

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield test_engine

    await test_engine.dispose()


@pytest.fixture
async def db_session(engine):
    """测试数据库会话"""
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as session:
        yield session
        await session.rollback()


@pytest.fixture
async def db(db_session):
    """别名 fixture - 简化测试代码"""
    return db_session


@pytest.fixture
async def fake_redis():
    """Fresh fake Redis instance for each test."""
    return FakeRedis()


@pytest.fixture
async def client(engine, fake_redis):
    """测试 HTTP 客户端"""
    # No-op lifespan to prevent Redis initialization in tests
    @asynccontextmanager
    async def test_lifespan(app):
        yield

    app = create_app()
    app.router.lifespan_context = test_lifespan

    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with async_session() as session:
            yield session

    async def override_get_redis():
        yield fake_redis

    app.dependency_overrides[get_db] = override_get_db
    # Import get_redis dynamically to avoid early initialization
    from app.db.redis import get_redis
    app.dependency_overrides[get_redis] = override_get_redis

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test"
    ) as ac:
        yield ac


@pytest.fixture
async def test_user(db_session: AsyncSession) -> User:
    """创建测试用户"""
    from app.services.password import hash_password
    user = User(email="test@example.com", hashed_password=hash_password("password123"))
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
def auth_headers():
    """生成认证头工厂（返回可调用的工厂函数）"""
    def _auth_headers(user_id: int) -> dict:
        token = create_access_token(user_id)
        return {"Authorization": f"Bearer {token}"}
    return _auth_headers


@pytest.fixture
def worker_token() -> str:
    """返回 Worker 令牌"""
    settings = get_settings()
    return settings.gpu_worker_token
