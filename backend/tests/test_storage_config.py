from unittest.mock import patch

from app.config import clear_settings_cache
from app.services.storage import StorageService


def test_aliyun_storage_uses_oss_compatible_requests(monkeypatch):
    monkeypatch.setenv("S3_ENDPOINT", "https://oss-cn-beijing.aliyuncs.com")
    clear_settings_cache()
    try:
        with patch("app.services.storage.boto3.client") as factory:
            StorageService()
        config = factory.call_args.kwargs["config"]
        assert config.s3["addressing_style"] == "virtual"
        assert config.s3["payload_signing_enabled"] is False
        assert config.request_checksum_calculation == "when_required"
        assert config.response_checksum_validation == "when_required"
    finally:
        clear_settings_cache()


def test_minio_storage_keeps_path_style(monkeypatch):
    monkeypatch.setenv("S3_ENDPOINT", "http://minio:9000")
    clear_settings_cache()
    try:
        with patch("app.services.storage.boto3.client") as factory:
            StorageService()
        config = factory.call_args.kwargs["config"]
        assert config.s3["addressing_style"] == "path"
    finally:
        clear_settings_cache()
