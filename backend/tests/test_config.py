"""配置测试"""
import pytest
from pydantic import ValidationError
from app.config import Settings


def test_production_mode_rejects_debug():
    """生产模式不能启用 debug"""
    with pytest.raises(ValueError, match="生产模式不能启用 debug"):
        Settings(
            environment="production",
            debug=True,
            database_url="postgresql://user:pass@localhost/kouboo",
            redis_url="redis://localhost",
            secret_key="a" * 64,
            gpu_worker_token="b" * 64,
            s3_endpoint="http://localhost:9000",
            s3_access_key="minioadmin",
            s3_secret_key="minioadmin",
            s3_bucket="kouboo"
        )


def test_production_mode_requires_long_secret_key():
    """生产模式 secret_key 必须至少 64 字符"""
    with pytest.raises(ValueError, match="生产模式 secret_key 必须至少 64 字符"):
        Settings(
            environment="production",
            debug=False,
            database_url="postgresql://user:pass@localhost/kouboo",
            redis_url="redis://localhost",
            secret_key="a" * 32,  # 只有 32 字符
            gpu_worker_token="b" * 64,
            s3_endpoint="http://localhost:9000",
            s3_access_key="minioadmin",
            s3_secret_key="minioadmin",
            s3_bucket="kouboo"
        )


def test_development_config_is_valid():
    """开发环境配置有效"""
    config = Settings(
        environment="development",
        debug=True,
        database_url="postgresql://user:pass@localhost/kouboo",
        redis_url="redis://localhost",
        secret_key="a" * 32,
        gpu_worker_token="b" * 32,
        s3_endpoint="http://localhost:9000",
        s3_access_key="minioadmin",
        s3_secret_key="minioadmin",
        s3_bucket="kouboo"
    )
    assert config.environment == "development"
    assert config.debug is True


def test_production_config_is_valid():
    """生产环境配置有效"""
    config = Settings(
        environment="production",
        debug=False,
        database_url="postgresql://user:pass@prod-db/kouboo",
        redis_url="redis://prod-redis",
        secret_key="a" * 64,
        gpu_worker_token="b" * 64,
        s3_endpoint="https://oss.aliyun.com",
        s3_access_key="prod-key",
        s3_secret_key="prod-secret",
        s3_bucket="kouboo-prod"
    )
    assert config.environment == "production"
    assert config.debug is False


def test_secret_key_must_be_at_least_32_chars():
    """secret_key 必须至少 32 字符"""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            database_url="postgresql://user:pass@localhost/kouboo",
            redis_url="redis://localhost",
            secret_key="short",  # 太短
            gpu_worker_token="a" * 32,
            s3_endpoint="http://localhost:9000",
            s3_access_key="minioadmin",
            s3_secret_key="minioadmin",
            s3_bucket="kouboo"
        )
    assert "secret_key" in str(exc_info.value)


def test_gpu_worker_token_must_be_at_least_32_chars():
    """gpu_worker_token 必须至少 32 字符"""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            database_url="postgresql://user:pass@localhost/kouboo",
            redis_url="redis://localhost",
            secret_key="a" * 32,
            gpu_worker_token="short",  # 太短
            s3_endpoint="http://localhost:9000",
            s3_access_key="minioadmin",
            s3_secret_key="minioadmin",
            s3_bucket="kouboo"
        )
    assert "gpu_worker_token" in str(exc_info.value)


def test_production_mode_requires_long_gpu_worker_token():
    """生产模式 gpu_worker_token 必须至少 64 字符"""
    with pytest.raises(ValueError, match="生产模式 gpu_worker_token 必须至少 64 字符"):
        Settings(
            environment="production",
            debug=False,
            database_url="postgresql://user:pass@localhost/kouboo",
            redis_url="redis://localhost",
            secret_key="a" * 64,
            gpu_worker_token="a" * 32,  # 只有 32 字符
            s3_endpoint="http://localhost:9000",
            s3_access_key="minioadmin",
            s3_secret_key="minioadmin",
            s3_bucket="kouboo"
        )


def test_production_mode_rejects_equal_tokens():
    """生产模式拒绝 secret_key 与 gpu_worker_token 相同"""
    with pytest.raises(ValueError, match="生产模式 secret_key 和 gpu_worker_token 必须不同"):
        Settings(
            environment="production",
            debug=False,
            database_url="postgresql://user:pass@localhost/kouboo",
            redis_url="redis://localhost",
            secret_key="a" * 64,
            gpu_worker_token="a" * 64,  # 与 secret_key 相同
            s3_endpoint="http://localhost:9000",
            s3_access_key="minioadmin",
            s3_secret_key="minioadmin",
            s3_bucket="kouboo"
        )
