import asyncio

import pytest

from worker.remote_media import (
    MAX_BYTES,
    RemoteMediaHTTPError,
    RemoteMediaSecurityError,
    download_remote_media,
)


class FakeResponse:
    def __init__(self, status_code=200, *, headers=None, chunks=(), location=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._chunks = chunks
        if location is not None:
            self.headers["location"] = location

    @property
    def content(self):
        raise AssertionError("streaming downloader must not read response.content")

    async def aiter_bytes(self, _chunk_size):
        for chunk in self._chunks:
            yield chunk


class FakeStream:
    def __init__(self, response):
        self.response = response

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, *_args):
        return None


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []
        self.kwargs = []

    def stream(self, _method, url, **_kwargs):
        self.urls.append(url)
        self.kwargs.append(_kwargs)
        return FakeStream(self.responses.pop(0))


async def public_resolver(_host: str) -> set[str]:
    return {"93.184.216.34"}


def public_peer(_response: FakeResponse) -> str:
    return "93.184.216.34"


@pytest.mark.asyncio
async def test_download_streams_chunks_without_reading_response_content(tmp_path):
    client = FakeClient([FakeResponse(chunks=[b"aaaa", b"bbbb"])])
    destination = tmp_path / "source.mp4"

    size = await download_remote_media(
        client,
        "https://cdn.example/source.mp4?secret=hidden",
        destination,
        cancel_check=lambda: False,
        resolver=public_resolver,
        peer_ip_getter=public_peer,
    )

    assert size == 8
    assert destination.read_bytes() == b"aaaabbbb"
    assert client.urls == ["https://cdn.example/source.mp4?secret=hidden"]
    assert client.kwargs[0]["timeout"].connect == 10


@pytest.mark.asyncio
async def test_redirect_to_private_address_is_rejected(tmp_path):
    async def resolver(host: str) -> set[str]:
        return {"10.0.0.1"} if host == "private.example" else {"93.184.216.34"}

    client = FakeClient(
        [FakeResponse(302, location="https://private.example/source.mp4")]
    )
    with pytest.raises(RemoteMediaSecurityError):
        await download_remote_media(
            client,
            "https://cdn.example/source.mp4",
            tmp_path / "source.mp4",
            cancel_check=lambda: False,
            resolver=resolver,
            peer_ip_getter=public_peer,
        )


@pytest.mark.asyncio
async def test_private_connected_peer_is_rejected(tmp_path):
    client = FakeClient([FakeResponse(chunks=[b"should-not-write"])])
    with pytest.raises(RemoteMediaSecurityError):
        await download_remote_media(
            client,
            "https://cdn.example/source.mp4",
            tmp_path / "source.mp4",
            cancel_check=lambda: False,
            resolver=public_resolver,
            peer_ip_getter=lambda _response: "192.168.1.2",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "blocked_ip",
    ["127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.1.2", "::1"],
)
async def test_download_rejects_non_global_addresses(tmp_path, blocked_ip):
    async def resolver(_host: str) -> set[str]:
        return {blocked_ip}

    client = FakeClient([])
    with pytest.raises(RemoteMediaSecurityError):
        await download_remote_media(
            client,
            "https://cdn.example/source.mp4",
            tmp_path / "source.mp4",
            cancel_check=lambda: False,
            resolver=resolver,
        )
    assert client.urls == []


@pytest.mark.asyncio
async def test_download_rejects_oversized_content_length(tmp_path):
    client = FakeClient([FakeResponse(headers={"content-length": str(MAX_BYTES + 1)})])
    with pytest.raises(RemoteMediaSecurityError):
        await download_remote_media(
            client,
            "https://cdn.example/source.mp4",
            tmp_path / "source.mp4",
            cancel_check=lambda: False,
            resolver=public_resolver,
            peer_ip_getter=public_peer,
        )


@pytest.mark.asyncio
async def test_download_removes_partial_file_on_http_failure(tmp_path):
    destination = tmp_path / "source.mp4"
    client = FakeClient([FakeResponse(403, chunks=[b"partial"])])

    with pytest.raises(RemoteMediaHTTPError) as exc_info:
        await download_remote_media(
            client,
            "https://cdn.example/source.mp4?signature=secret",
            destination,
            cancel_check=lambda: False,
            resolver=public_resolver,
            peer_ip_getter=public_peer,
        )

    assert exc_info.value.status_code == 403
    assert not destination.exists()


@pytest.mark.asyncio
async def test_download_stops_between_chunks_and_cleans_up(tmp_path):
    destination = tmp_path / "source.mp4"
    cancelled = False

    def cancel_check():
        return cancelled

    class CancellingResponse(FakeResponse):
        async def aiter_bytes(self, _chunk_size):
            nonlocal cancelled
            yield b"partial"
            cancelled = True
            yield b"must-not-write"

    client = FakeClient([CancellingResponse()])
    with pytest.raises(asyncio.CancelledError):
        await download_remote_media(
            client,
            "https://cdn.example/source.mp4",
            destination,
            cancel_check=cancel_check,
            resolver=public_resolver,
            peer_ip_getter=public_peer,
        )

    assert not destination.exists()
