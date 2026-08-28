"""认证 API 测试"""
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models import User, RefreshToken
from app.services.password import hash_password


@pytest.mark.asyncio
async def test_register_success(client: AsyncClient):
    """测试用户注册成功"""
    response = await client.post("/auth/register", json={
        "email": "test@example.com",
        "password": "password123"
    })
    assert response.status_code == 201
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_register_duplicate_email(client: AsyncClient, db_session: AsyncSession):
    """测试重复邮箱注册失败"""
    # 先创建一个用户
    user = User(email="existing@example.com", hashed_password=hash_password("pass"), is_active=True)
    db_session.add(user)
    await db_session.commit()

    # 尝试用相同邮箱注册
    response = await client.post("/auth/register", json={
        "email": "existing@example.com",
        "password": "password123"
    })
    assert response.status_code == 409
    assert "邮箱已被注册" in response.json()["detail"]


@pytest.mark.asyncio
async def test_register_weak_password(client: AsyncClient):
    """测试弱密码注册失败"""
    response = await client.post("/auth/register", json={
        "email": "test@example.com",
        "password": "short"
    })
    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_login_success(client: AsyncClient, db_session: AsyncSession):
    """测试登录成功"""
    # 先注册用户
    user = User(
        email="login@example.com",
        hashed_password=hash_password("password123"),
        is_active=True
    )
    db_session.add(user)
    await db_session.commit()

    # 登录
    response = await client.post("/auth/login", json={
        "email": "login@example.com",
        "password": "password123"
    })
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient, db_session: AsyncSession):
    """测试密码错误"""
    user = User(
        email="wrong@example.com",
        hashed_password=hash_password("correct_password"),
        is_active=True
    )
    db_session.add(user)
    await db_session.commit()

    response = await client.post("/auth/login", json={
        "email": "wrong@example.com",
        "password": "wrong_password"
    })
    assert response.status_code == 401
    assert "邮箱或密码错误" in response.json()["detail"]


@pytest.mark.asyncio
async def test_login_inactive_user(client: AsyncClient, db_session: AsyncSession):
    """测试禁用账号登录失败"""
    user = User(
        email="inactive@example.com",
        hashed_password=hash_password("password123"),
        is_active=False
    )
    db_session.add(user)
    await db_session.commit()

    response = await client.post("/auth/login", json={
        "email": "inactive@example.com",
        "password": "password123"
    })
    assert response.status_code == 403
    assert "账号已被禁用" in response.json()["detail"]


@pytest.mark.asyncio
async def test_refresh_token_success(client: AsyncClient, db_session: AsyncSession):
    """测试刷新令牌成功"""
    # 注册并获取令牌
    response = await client.post("/auth/register", json={
        "email": "refresh@example.com",
        "password": "password123"
    })
    tokens = response.json()
    old_refresh_token = tokens["refresh_token"]

    # 刷新令牌
    response = await client.post("/auth/refresh", json={
        "refresh_token": old_refresh_token
    })
    assert response.status_code == 200
    new_tokens = response.json()
    assert "access_token" in new_tokens
    assert "refresh_token" in new_tokens
    assert new_tokens["refresh_token"] != old_refresh_token

    # 验证旧令牌已被撤销
    result = await db_session.execute(
        select(RefreshToken).where(RefreshToken.token == old_refresh_token)
    )
    old_token = result.scalar_one()
    assert old_token.revoked is True


@pytest.mark.asyncio
async def test_refresh_with_revoked_token(client: AsyncClient, db_session: AsyncSession):
    """测试使用已撤销的令牌刷新失败"""
    # 注册并获取令牌
    response = await client.post("/auth/register", json={
        "email": "revoked@example.com",
        "password": "password123"
    })
    tokens = response.json()
    refresh_token = tokens["refresh_token"]

    # 撤销令牌
    result = await db_session.execute(
        select(RefreshToken).where(RefreshToken.token == refresh_token)
    )
    token = result.scalar_one()
    token.revoked = True
    await db_session.commit()

    # 尝试使用已撤销的令牌
    response = await client.post("/auth/refresh", json={
        "refresh_token": refresh_token
    })
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_logout_success(client: AsyncClient, db_session: AsyncSession):
    """测试退出登录成功"""
    # 注册并获取令牌
    response = await client.post("/auth/register", json={
        "email": "logout@example.com",
        "password": "password123"
    })
    tokens = response.json()
    refresh_token = tokens["refresh_token"]

    # 退出登录
    response = await client.post("/auth/logout", json={
        "refresh_token": refresh_token
    })
    assert response.status_code == 204

    # 验证令牌已被撤销
    result = await db_session.execute(
        select(RefreshToken).where(RefreshToken.token == refresh_token)
    )
    token = result.scalar_one()
    assert token.revoked is True


@pytest.mark.asyncio
async def test_logout_invalid_token(client: AsyncClient):
    """测试使用无效令牌退出（幂等）"""
    response = await client.post("/auth/logout", json={
        "refresh_token": "invalid_token"
    })
    assert response.status_code == 204  # 幂等，无效令牌也返回成功


def test_refresh_token_expiry_uses_timezone_aware_column():
    assert RefreshToken.__table__.c.expires_at.type.timezone is True
