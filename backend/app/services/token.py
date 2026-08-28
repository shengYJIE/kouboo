"""JWT 令牌服务"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from jose import JWTError, jwt
from app.config import get_settings


def create_access_token(user_id: int) -> str:
    """创建访问令牌（短期，不可撤销）"""
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=30)
    payload = {"sub": str(user_id), "exp": expire, "type": "access", "jti": str(uuid4())}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def create_refresh_token(user_id: int) -> tuple[str, datetime]:
    """创建刷新令牌（长期，可撤销）

    Returns:
        (token, expires_at)
    """
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(days=7)
    payload = {"sub": str(user_id), "exp": expire, "type": "refresh", "jti": str(uuid4())}
    token = jwt.encode(payload, settings.secret_key, algorithm="HS256")
    return token, expire


def decode_token(token: str) -> dict:
    """解码令牌"""
    settings = get_settings()
    return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
