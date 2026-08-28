from unittest.mock import patch

from worker.storage import StorageClient


def test_aliyun_storage_disables_checksum_trailer():
    storage = StorageClient(
        "https://oss-cn-beijing.aliyuncs.com",
        "key",
        "secret",
        "bucket",
        region="cn-beijing",
    )
    with patch("worker.storage.boto3.client") as factory:
        storage._get_s3_client()
    config = factory.call_args.kwargs["config"]
    assert config.s3["addressing_style"] == "virtual"
    assert config.s3["payload_signing_enabled"] is False
    assert config.request_checksum_calculation == "when_required"
    assert config.response_checksum_validation == "when_required"
    assert factory.call_args.kwargs["region_name"] == "cn-beijing"


def test_minio_storage_keeps_path_style():
    storage = StorageClient("http://minio:9000", "key", "secret", "bucket")
    with patch("worker.storage.boto3.client") as factory:
        storage._get_s3_client()
    config = factory.call_args.kwargs["config"]
    assert config.s3["addressing_style"] == "path"
