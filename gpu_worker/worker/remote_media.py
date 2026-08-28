"""Bounded, SSRF-checked streaming downloads for ephemeral remote media."""
import asyncio
import ipaddress
import logging
import socket
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import urljoin, urlsplit

import httpx

logger = logging.getLogger(__name__)

MAX_BYTES = 500 * 1024 * 1024
MAX_REDIRECTS = 5
TOTAL_TIMEOUT_SECONDS = 120
CHUNK_SIZE = 1024 * 1024
REQUEST_TIMEOUT = httpx.Timeout(TOTAL_TIMEOUT_SECONDS, connect=10.0)

Resolver = Callable[[str], Awaitable[set[str]]]
PeerIPGetter = Callable[[object], str]


class RemoteMediaError(RuntimeError):
    """Base error for a remote media download."""


class RemoteMediaSecurityError(RemoteMediaError):
    """The URL, redirect, peer, or size limit is unsafe."""


class RemoteMediaHTTPError(RemoteMediaError):
    def __init__(self, status_code: int):
        self.status_code = status_code
        super().__init__(f"Remote media returned HTTP {status_code}")


async def resolve_ips(host: str) -> set[str]:
    records = await asyncio.to_thread(
        socket.getaddrinfo,
        host,
        443,
        type=socket.SOCK_STREAM,
    )
    return {str(record[4][0]) for record in records}


def require_global_ip(value: str) -> None:
    try:
        address = ipaddress.ip_address(value)
    except ValueError as error:
        raise RemoteMediaSecurityError("Remote media peer address is invalid") from error
    if not address.is_global:
        raise RemoteMediaSecurityError("Remote media address is not public")


def _safe_url(url: str) -> str:
    parsed = urlsplit(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"


def _connected_peer_ip(response: object) -> str:
    extensions = getattr(response, "extensions", {})
    stream = extensions.get("network_stream")
    if stream is None:
        raise RemoteMediaSecurityError("Remote media peer is unavailable")
    peer = stream.get_extra_info("server_addr")
    if not peer:
        raise RemoteMediaSecurityError("Remote media peer is unavailable")
    return peer[0]


def _validate_url(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise RemoteMediaSecurityError("Remote media URL must use HTTPS")
    if parsed.username or parsed.password:
        raise RemoteMediaSecurityError("Remote media URL credentials are not allowed")
    return parsed.hostname


async def _validate_host(host: str, resolver: Resolver) -> None:
    addresses = await resolver(host)
    if not addresses:
        raise RemoteMediaSecurityError("Remote media host has no address")
    for address in addresses:
        require_global_ip(address)


async def download_remote_media(
    client: Any,
    url: str,
    destination: Path,
    *,
    cancel_check: Callable[[], bool],
    resolver: Resolver = resolve_ips,
    peer_ip_getter: PeerIPGetter = _connected_peer_ip,
) -> int:
    """Stream one bounded HTTPS resource to disk and return its byte count."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    current_url = url
    redirects = 0
    total = 0

    try:
        async with asyncio.timeout(TOTAL_TIMEOUT_SECONDS):
            while True:
                if cancel_check():
                    raise asyncio.CancelledError()
                host = _validate_url(current_url)
                await _validate_host(host, resolver)
                logger.info("Downloading remote media from %s", _safe_url(current_url))

                async with client.stream(
                    "GET",
                    current_url,
                    follow_redirects=False,
                    timeout=REQUEST_TIMEOUT,
                    headers={"User-Agent": "Kouboo-RTX/1.0", "Accept-Encoding": "identity"},
                ) as response:
                    require_global_ip(peer_ip_getter(response))
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location or redirects >= MAX_REDIRECTS:
                            raise RemoteMediaSecurityError("Remote media redirect limit exceeded")
                        current_url = urljoin(current_url, location)
                        redirects += 1
                        continue
                    if response.status_code != 200:
                        raise RemoteMediaHTTPError(response.status_code)

                    content_length = response.headers.get("content-length")
                    if content_length is not None:
                        try:
                            declared_size = int(content_length)
                        except ValueError as error:
                            raise RemoteMediaSecurityError("Remote media size is invalid") from error
                        if declared_size < 0 or declared_size > MAX_BYTES:
                            raise RemoteMediaSecurityError("Remote media exceeds size limit")

                    with destination.open("wb") as output:
                        async for chunk in response.aiter_bytes(CHUNK_SIZE):
                            if cancel_check():
                                raise asyncio.CancelledError()
                            if not chunk:
                                continue
                            total += len(chunk)
                            if total > MAX_BYTES:
                                raise RemoteMediaSecurityError("Remote media exceeds size limit")
                            output.write(chunk)
                    return total
    except BaseException:
        try:
            destination.unlink(missing_ok=True)
        except OSError:
            logger.warning("Failed to remove remote media file %s", destination.name)
        raise
