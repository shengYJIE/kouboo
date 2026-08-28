"""认证 API"""
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from jose import JWTError
from redis.asyncio import Redis

from app.db.session import get_db
from app.db.redis import get_redis
from app.models import User, RefreshToken
from app.schemas.auth import (
    UserRegister, UserLogin, TokenResponse, RefreshRequest, UserResponse
)
from app.services.password import hash_password, verify_password
from app.services.token import create_access_token, create_refresh_token, decode_token
from app.services.rate_limit import check_login_rate_limit, RateLimitExceeded
from app.services.audit_log import emit_audit_event

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(data: UserRegister, db: AsyncSession = Depends(get_db)):
    """注册新用户"""
    # 检查邮箱是否已存在
    result = await db.execute(select(User).where(User.email == data.email))
    if result.scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "邮箱已被注册")

    # 创建用户
    user = User(
        email=data.email,
        hashed_password=hash_password(data.password),
        is_active=True
    )
    db.add(user)
    await db.flush()

    # 生成令牌
    access_token = create_access_token(user.id)
    refresh_token_str, expires_at = create_refresh_token(user.id)

    # 保存刷新令牌
    refresh_token = RefreshToken(
        token=refresh_token_str,
        owner_user_id=user.id,
        expires_at=expires_at,
        revoked=False
    )
    db.add(refresh_token)
    await db.commit()

    return TokenResponse(access_token=access_token, refresh_token=refresh_token_str)


@router.post("/login", response_model=TokenResponse)
async def login(
    data: UserLogin,
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis)
):
    """用户登录"""
    request_id = getattr(request.state, "request_id", "unknown")

    # Enforce rate limit before password verification
    try:
        await check_login_rate_limit(data.email, redis)
    except RateLimitExceeded as e:
        # Rate-limited audit with unknown actor
        emit_audit_event(
            event="security.login",
            request_id=request_id,
            actor_id=None,
            resource_type="session",
            resource_id="rate_limited",
            outcome="rate_limited",
            email=data.email,
        )
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many login attempts",
            headers={"Retry-After": str(e.retry_after)}
        )

    result = await db.execute(select(User).where(User.email == data.email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(data.password, user.hashed_password):
        # Failed login audit
        emit_audit_event(
            event="security.login",
            request_id=request_id,
            actor_id=user.id if user else None,
            resource_type="session",
            resource_id="invalid_credentials",
            outcome="invalid_credentials",
            email=data.email,
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "邮箱或密码错误")

    if not user.is_active:
        # Disabled account audit
        emit_audit_event(
            event="security.login",
            request_id=request_id,
            actor_id=user.id,
            resource_type="session",
            resource_id="account_disabled",
            outcome="denied",
            email=data.email,
        )
        raise HTTPException(status.HTTP_403_FORBIDDEN, "账号已被禁用")

    # 生成令牌
    access_token = create_access_token(user.id)
    refresh_token_str, expires_at = create_refresh_token(user.id)

    # 保存刷新令牌
    refresh_token = RefreshToken(
        token=refresh_token_str,
        owner_user_id=user.id,
        expires_at=expires_at,
        revoked=False
    )
    db.add(refresh_token)
    await db.commit()

    # Successful login audit (after commit, using refresh token ID as resource)
    emit_audit_event(
        event="security.login",
        request_id=request_id,
        actor_id=user.id,
        resource_type="session",
        resource_id=refresh_token.id,
        outcome="success",
        email=data.email,
    )

    return TokenResponse(access_token=access_token, refresh_token=refresh_token_str)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(data: RefreshRequest, db: AsyncSession = Depends(get_db)):
    """刷新访问令牌"""
    try:
        payload = decode_token(data.refresh_token)
        if payload.get("type") != "refresh":
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "无效的刷新令牌")
        user_id = int(payload["sub"])
    except (JWTError, ValueError, KeyError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "无效的刷新令牌")

    # 检查令牌是否在数据库中且未被撤销
    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token == data.refresh_token,
            RefreshToken.owner_user_id == user_id,
            RefreshToken.revoked == False
        )
    )
    db_token = result.scalar_one_or_none()
    if not db_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "刷新令牌已失效")

    # 撤销旧令牌
    db_token.revoked = True

    # 生成新令牌对
    access_token = create_access_token(user_id)
    new_refresh_token_str, expires_at = create_refresh_token(user_id)

    new_refresh_token = RefreshToken(
        token=new_refresh_token_str,
        owner_user_id=user_id,
        expires_at=expires_at,
        revoked=False
    )
    db.add(new_refresh_token)
    await db.commit()

    return TokenResponse(access_token=access_token, refresh_token=new_refresh_token_str)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(data: RefreshRequest, db: AsyncSession = Depends(get_db)):
    """退出登录（撤销刷新令牌）"""
    try:
        payload = decode_token(data.refresh_token)
        user_id = int(payload["sub"])
    except (JWTError, ValueError, KeyError):
        # 令牌无效也视为成功（幂等）
        return

    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token == data.refresh_token,
            RefreshToken.owner_user_id == user_id
        )
    )
    db_token = result.scalar_one_or_none()
    if db_token:
        db_token.revoked = True
        await db.commit()
