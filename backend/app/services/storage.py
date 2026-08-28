"""OSS/S3 存储服务 - 预签名 URL 生成"""
from datetime import timedelta
from typing import Literal
import boto3
from botocore.client import Config

from app.config import get_settings


def _s3_config(endpoint: str) -> Config:
    addressing_style = "virtual" if "aliyuncs.com" in endpoint else "path"
    return Config(
        signature_version="s3v4",
        s3={
            "addressing_style": addressing_style,
            "payload_signing_enabled": False,
        },
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
    )


class StorageService:
    """S3/OSS 存储服务"""

    def __init__(self):
        settings = get_settings()
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=_s3_config(settings.s3_endpoint)
        )
        self.bucket = settings.s3_bucket

    def get_user_asset_key(self, user_id: int, asset_type: str, filename: str) -> str:
        """生成用户专属 S3 键路径"""
        return f"users/{user_id}/assets/{asset_type}/{filename}"

    def generate_presigned_upload_url(
        self,
        s3_key: str,
        content_type: str,
        expires_in: int = 3600
    ) -> str:
        """生成预签名上传 URL（PUT 方法）"""
        url = self.client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": s3_key,
                "ContentType": content_type
            },
            ExpiresIn=expires_in
        )
        return url

    def generate_presigned_download_url(
        self,
        s3_key: str,
        expires_in: int = 3600
    ) -> str:
        """生成预签名下载 URL（GET 方法）"""
        url = self.client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": s3_key
            },
            ExpiresIn=expires_in
        )
        return url

    def upload_file(self, local_path, s3_key: str, content_type: str) -> None:
        """Upload one trusted server-side file to a private object key."""
        self.client.upload_file(
            str(local_path),
            self.bucket,
            s3_key,
            ExtraArgs={"ContentType": content_type},
        )

    def download_file(self, s3_key: str, local_path) -> None:
        """Download one private object into a trusted server workspace."""
        self.client.download_file(self.bucket, s3_key, str(local_path))

    def get_object(self, s3_key: str):
        """Open one private object for authenticated API streaming."""
        return self.client.get_object(Bucket=self.bucket, Key=s3_key)

    def delete_object(self, s3_key: str) -> None:
        """删除对象（带瞬态错误重试，最多 3 次调用）"""
        from botocore.exceptions import (
            ClientError,
            ConnectionError as BotocoreConnectionError,
            ReadTimeoutError,
        )

        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                self.client.delete_object(Bucket=self.bucket, Key=s3_key)
                return
            except ClientError as e:
                # 非瞬态错误（4xx 或非标准瞬态代码）立即重新抛出
                status_code = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
                error_code = e.response.get("Error", {}).get("Code", "")

                transient_codes = {"ServiceUnavailable", "InternalError", "SlowDown", "RequestTimeout"}
                is_transient = status_code >= 500 or error_code in transient_codes

                if not is_transient or attempt == max_attempts:
                    raise
            except (BotocoreConnectionError, ReadTimeoutError):
                # 连接/超时错误属于瞬态
                if attempt == max_attempts:
                    raise


def get_storage_service() -> StorageService:
    """获取存储服务实例"""
    return StorageService()
