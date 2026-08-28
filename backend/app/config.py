"""配置管理 - 使用 Pydantic Settings"""
from functools import lru_cache
from pydantic import Field, PostgresDsn, RedisDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置"""
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    # 环境
    environment: str = Field(default="development", pattern="^(development|production)$")
    debug: bool = Field(default=True)

    # 数据库
    database_url: PostgresDsn

    # Redis
    redis_url: RedisDsn

    # 安全
    secret_key: str = Field(min_length=32)
    gpu_worker_token: str = Field(min_length=32)
    access_token_expire_minutes: int = Field(default=30, gt=0)
    refresh_token_expire_days: int = Field(default=7, gt=0)

    # S3/OSS (开发环境用 MinIO)
    s3_endpoint: str
    s3_access_key: str
    s3_secret_key: str
    s3_bucket: str
    s3_region: str = "us-east-1"

    def model_post_init(self, __context) -> None:
        """生产模式验证"""
        if self.environment == "production":
            if self.debug:
                raise ValueError("生产模式不能启用 debug")
            if len(self.secret_key) < 64:
                raise ValueError("生产模式 secret_key 必须至少 64 字符")
            if len(self.gpu_worker_token) < 64:
                raise ValueError("生产模式 gpu_worker_token 必须至少 64 字符")
            if self.secret_key == self.gpu_worker_token:
                raise ValueError("生产模式 secret_key 和 gpu_worker_token 必须不同")


@lru_cache
def get_settings() -> Settings:
    """获取配置单例"""
    return Settings()  # type: ignore[call-arg]


def clear_settings_cache() -> None:
    """清除配置缓存（测试用）"""
    get_settings.cache_clear()
