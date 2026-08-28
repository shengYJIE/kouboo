import logging
from unittest.mock import AsyncMock

import httpx
import pytest

from worker.storage import StorageClient


@pytest.mark.asyncio
async def test_download_asset_uses_lease_scoped_worker_route(tmp_path, caplog):
    requests: list[httpx.Request] = []
    download_url = "https://storage.invalid/source.wav?signature=secret"

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"download_url": download_url})

    backend_client = httpx.AsyncClient(
        base_url="https://backend.invalid",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    storage = StorageClient("https://s3.invalid", "key", "secret", "bucket")
    destination = tmp_path / "source.wav"
    storage.download_from_url = AsyncMock(return_value=destination)

    try:
        with caplog.at_level(logging.INFO):
            result = await storage.download_asset(
                7,
                destination,
                backend_client,
                task_id=42,
                worker_id="worker-001",
                lease_token="lease-001",
            )
    finally:
        await backend_client.aclose()

    assert result == destination
    assert len(requests) == 1
    request = requests[0]
    assert request.url.path == "/worker/tasks/42/assets/7/download"
    assert request.headers["X-Worker-Token"] == "worker-token"
    assert request.headers["X-Worker-ID"] == "worker-001"
    assert request.headers["X-Lease-Token"] == "lease-001"
    assert "signature=secret" not in caplog.text
    storage.download_from_url.assert_awaited_once_with(
        download_url,
        destination,
        http_client=None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code,error_code,retryable",
    [(503, "OSS_TEMPORARY", True), (404, "OSS_ACCESS_DENIED", False)],
)
async def test_storage_download_classifies_http_failures(
    tmp_path, status_code, error_code, retryable
):
    from worker.failures import PermanentTaskError, RetryableTaskError

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    storage = StorageClient("https://s3.invalid", "key", "secret", "bucket")
    expected = RetryableTaskError if retryable else PermanentTaskError
    try:
        with pytest.raises(expected) as exc:
            await storage.download_from_url(
                "https://s3.invalid/object", tmp_path / "object", client
            )
    finally:
        await client.aclose()

    assert exc.value.code == error_code
