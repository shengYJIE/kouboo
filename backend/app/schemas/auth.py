"""认证相关 schemas"""
from pydantic import BaseModel, EmailStr, Field


class UserRegister(BaseModel):
    """用户注册请求"""
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    """用户登录请求"""
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    """令牌响应"""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    """刷新令牌请求"""
    refresh_token: str


class UserResponse(BaseModel):
    """用户信息响应"""
    id: int
    email: str
    is_active: bool

    class Config:
        from_attributes = True
