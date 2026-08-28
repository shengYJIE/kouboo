"""Centralized storage download/upload without logging credentials"""
import asyncio
import logging
from pathlib import Path
import httpx
import boto3
from botocore.client import Config
from botocore.exceptions import (
    ClientError,
    ConnectTimeoutError,
    ConnectionClosedError,
    EndpointConnectionError,
    ReadTimeoutError,
)

from worker.failures import PermanentTaskError, RetryableTaskError

logger = logging.getLogger(__name__)


def _raise_http_storage_error(exc: httpx.HTTPStatusError) -> None:
    status_code = exc.response.status_code
    message = f"Storage request failed with HTTP {status_code}"
    if status_code == 429 or status_code >= 500:
        raise RetryableTaskError("OSS_TEMPORARY", message) from None
    raise PermanentTaskError("OSS_ACCESS_DENIED", message) from None


def _raise_s3_error(exc: Exception) -> None:
    if isinstance(
        exc,
        (EndpointConnectionError, ConnectionClosedError, ReadTimeoutError, ConnectTimeoutError),
    ):
        raise RetryableTaskError("OSS_TEMPORARY", "Storage request failed") from None
    if isinstance(exc, ClientError):
        status_code = int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0))
        if status_code == 429 or status_code >= 500:
            raise RetryableTaskError("OSS_TEMPORARY", "Storage request failed") from None
        raise PermanentTaskError("OSS_ACCESS_DENIED", "Storage request denied") from None
    raise exc


def s3_client_config(endpoint: str) -> Config:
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


class StorageClient:
    """S3-compatible storage client with credential-safe logging"""

    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        region: str = "cn-beijing",
    ):
        self.endpoint = endpoint
        self.access_key = access_key
        self.secret_key = secret_key
        self.bucket = bucket
        self.region = region
        self._s3_client = None

    def _get_s3_client(self):
        """Lazy S3 client initialization"""
        if self._s3_client is None:
            self._s3_client = boto3.client(
                "s3",
                endpoint_url=self.endpoint,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                region_name=self.region,
                config=s3_client_config(self.endpoint),
            )
        return self._s3_client

    async def download_from_url(
        self,
        url: str,
        destination: Path,
        http_client: httpx.AsyncClient | None = None
    ) -> Path:
        """Download file from HTTP(S) URL without logging the full URL

        Args:
            url: Source URL (may contain presigned tokens)
            destination: Local path to write
            http_client: Optional httpx client to reuse

        Returns:
            Destination path
        """
        # Log only the path component, not query parameters that may contain tokens
        from urllib.parse import urlparse
        parsed = urlparse(url)
        safe_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        logger.info(f"Downloading from {safe_url}")

        close_client = False
        if http_client is None:
            http_client = httpx.AsyncClient()
            close_client = True

        try:
            try:
                response = await http_client.get(url)
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                _raise_http_storage_error(exc)
            except httpx.RequestError:
                raise RetryableTaskError(
                    "OSS_TEMPORARY", "Storage download request failed"
                ) from None
            destination.write_bytes(response.content)
            logger.info(f"Downloaded {len(response.content)} bytes to {destination.name}")
            return destination
        finally:
            if close_client:
                await http_client.aclose()

    async def upload_to_s3(
        self,
        local_path: Path,
        s3_key: str,
        content_type: str = "application/octet-stream"
    ) -> str:
        """Upload without blocking the event loop that carries heartbeats."""
        return await asyncio.to_thread(
            self._upload_to_s3,
            local_path,
            s3_key,
            content_type,
        )

    async def delete_from_s3(self, s3_key: str) -> None:
        """Delete an object without blocking the heartbeat event loop."""
        try:
            await asyncio.to_thread(
                self._get_s3_client().delete_object,
                Bucket=self.bucket,
                Key=s3_key,
            )
        except Exception as exc:
            _raise_s3_error(exc)

    def _upload_to_s3(
        self,
        local_path: Path,
        s3_key: str,
        content_type: str,
    ) -> str:
        """Upload file to S3 and return a presigned URL

        Args:
            local_path: Local file to upload
            s3_key: S3 object key
            content_type: MIME type

        Returns:
            Presigned GET URL (not logged)
        """
        try:
            client = self._get_s3_client()
            logger.info(f"Uploading {local_path.name} to s3://{self.bucket}/{s3_key}")
            with open(local_path, "rb") as f:
                client.put_object(
                    Bucket=self.bucket,
                    Key=s3_key,
                    Body=f,
                    ContentType=content_type,
                )

            # Generate presigned URL but don't log it
            url = client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": s3_key},
                ExpiresIn=7 * 24 * 3600,
            )
        except Exception as exc:
            _raise_s3_error(exc)

        logger.info(f"Uploaded to s3://{self.bucket}/{s3_key}")
        return url

    async def download_asset(
        self,
        asset_id: int,
        destination: Path,
        backend_client: httpx.AsyncClient,
        *,
        task_id: int,
        worker_id: str,
        lease_token: str,
    ) -> Path:
        """Download an asset through the current task lease.

        Args:
            asset_id: Backend asset ID
            destination: Local path to write
            backend_client: Authenticated backend client

        Returns:
            Destination path
        """
        logger.info("Fetching task-scoped download URL for asset %s", asset_id)
        try:
            response = await backend_client.get(
                f"/worker/tasks/{task_id}/assets/{asset_id}/download",
                headers={
                    "X-Worker-ID": worker_id,
                    "X-Lease-Token": lease_token,
                },
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            _raise_http_storage_error(exc)
        except httpx.RequestError:
            raise RetryableTaskError(
                "BACKEND_TEMPORARY", "Backend asset request failed"
            ) from None
        download_data = response.json()

        # Download from presigned URL without logging it
        return await self.download_from_url(
            download_data["download_url"],
            destination,
            http_client=None  # Use a fresh client to avoid auth header leakage
        )
