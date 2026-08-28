"""安全测试：SSRF（服务器端请求伪造）防护"""
import pytest
import socket
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import MockTransport, Request, Response
from app.services import ssrf_guard


class FakeNetworkStream:
    """Fake network stream for testing peer validation"""
    def __init__(self, ip: str, port: int = 80):
        self._ip = ip
        self._port = port

    def get_extra_info(self, key: str):
        if key == "server_addr":
            return (self._ip, self._port)
        return None


@pytest.mark.asyncio
async def test_ssrf_blocks_localhost():
    """阻止访问 localhost"""
    # Test resolve_host returns deduplicated list of IP strings from A and AAAA records
    with patch.object(socket, "getaddrinfo") as mock_getaddrinfo:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80)),
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 80, 0, 0)),
        ]
        addresses = ssrf_guard.resolve_host("localhost")
        assert "127.0.0.1" in addresses
        assert "::1" in addresses
        assert len(addresses) == len(set(addresses))  # deduplicated

    # Test validate_initial_url rejects localhost
    with pytest.raises(ssrf_guard.UnsafeURL):
        await ssrf_guard.validate_initial_url("http://localhost:8000/admin")

    with pytest.raises(ssrf_guard.UnsafeURL):
        await ssrf_guard.validate_initial_url("http://127.0.0.1:8000/admin")

    with pytest.raises(ssrf_guard.UnsafeURL):
        await ssrf_guard.validate_initial_url("http://127.0.0.2/admin")

    with pytest.raises(ssrf_guard.UnsafeURL):
        await ssrf_guard.validate_initial_url("http://127.255.255.255/admin")


@pytest.mark.asyncio
async def test_ssrf_blocks_private_networks():
    """阻止访问私有网络"""
    private_ips = [
        "http://10.0.0.1/secret",
        "http://10.255.255.255/secret",
        "http://172.16.0.1/secret",
        "http://172.31.255.255/secret",
        "http://192.168.0.1/secret",
        "http://192.168.255.255/secret",
    ]

    for url in private_ips:
        with pytest.raises(ssrf_guard.UnsafeURL):
            await ssrf_guard.validate_initial_url(url)


@pytest.mark.asyncio
async def test_ssrf_blocks_ipv6_localhost():
    """阻止访问 IPv6 localhost"""
    ipv6_localhost = [
        "http://[::1]/admin",
        "http://[0:0:0:0:0:0:0:1]/admin",
        "http://[::ffff:127.0.0.1]/admin",
    ]

    for url in ipv6_localhost:
        with pytest.raises(ssrf_guard.UnsafeURL):
            await ssrf_guard.validate_initial_url(url)


@pytest.mark.asyncio
async def test_ssrf_blocks_cloud_metadata_endpoints():
    """阻止访问云服务元数据端点"""
    cloud_metadata = [
        "http://169.254.169.254/latest/meta-data/",
        "http://169.254.169.254/metadata/instance",
        "http://metadata.google.internal/",
    ]

    for url in cloud_metadata:
        with pytest.raises(ssrf_guard.UnsafeURL):
            await ssrf_guard.validate_initial_url(url)


@pytest.mark.asyncio
async def test_ssrf_blocks_link_local():
    """阻止访问链路本地地址"""
    link_local = [
        "http://169.254.0.1/admin",
        "http://169.254.255.255/admin",
    ]

    for url in link_local:
        with pytest.raises(ssrf_guard.UnsafeURL):
            await ssrf_guard.validate_initial_url(url)


@pytest.mark.asyncio
async def test_ssrf_allows_public_urls():
    """允许访问公共 URL"""
    public_urls = [
        "https://www.douyin.com/video/123",
        "https://example.com/image.jpg",
        "https://8.8.8.8/test",
    ]

    for url in public_urls:
        with patch.object(socket, "getaddrinfo") as mock_getaddrinfo:
            mock_getaddrinfo.return_value = [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
            ]
            await ssrf_guard.validate_initial_url(url)


@pytest.mark.asyncio
async def test_ssrf_blocks_redirect_to_private():
    """阻止重定向到私有地址"""
    def mock_handler(request: Request) -> Response:
        if "evil.com" in str(request.url):
            # Return public peer 302 to private URL
            response = Response(302, headers={"Location": "http://192.168.1.1/admin"})
            response.extensions = {"network_stream": FakeNetworkStream("8.8.8.8", 80)}
            return response
        return Response(200, content=b"OK")

    import httpx
    transport = MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=transport)

    with patch.object(socket, "getaddrinfo") as mock_getaddrinfo:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 80))
        ]
        # Should reject private redirect target before making second request
        with pytest.raises(ssrf_guard.UnsafeURL):
            await ssrf_guard.fetch_url(client, "http://evil.com/start", max_redirects=5, max_bytes=1024*1024)


@pytest.mark.asyncio
async def test_ssrf_blocks_dns_rebinding():
    """防止 DNS 重绑定攻击"""
    call_count = {"count": 0}

    def side_effect(*args, **kwargs):
        call_count["count"] += 1
        if call_count["count"] == 1:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 80))]
        else:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.1", 80))]

    with patch.object(socket, "getaddrinfo", side_effect=side_effect):
        await ssrf_guard.validate_initial_url("http://rebind-attack.evil.com/")

        mock_response = MagicMock()
        mock_response.extensions = {"network_stream": FakeNetworkStream("192.168.1.1", 80)}

        with pytest.raises(ssrf_guard.UnsafeURL):
            await ssrf_guard.validate_connected_peer(mock_response, "rebind-attack.evil.com")


@pytest.mark.asyncio
async def test_ssrf_allows_public_peer_when_cdn_dns_answer_rotates():
    """A public CDN peer may differ from a second DNS lookup."""
    response = MagicMock()
    response.extensions = {"network_stream": FakeNetworkStream("1.1.1.1", 443)}

    with patch.object(socket, "getaddrinfo") as mock_getaddrinfo:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
        ]
        await ssrf_guard.validate_connected_peer(response, "cdn.example.com")


@pytest.mark.asyncio
async def test_ssrf_blocks_unicode_domain_tricks():
    """阻止 Unicode 域名欺骗"""
    tricky_urls = [
        "http://ⓛⓞⓒⓐⓛⓗⓞⓢⓣ/admin",
        "http://localhost\x00.example.com/admin",
    ]

    for url in tricky_urls:
        with pytest.raises((ssrf_guard.UnsafeURL, ValueError)):
            await ssrf_guard.validate_initial_url(url)


@pytest.mark.asyncio
async def test_ssrf_blocks_ip_obfuscation():
    """阻止 IP 地址混淆"""
    obfuscated_ips = [
        "http://2130706433/admin",
        "http://0x7f000001/admin",
        "http://0177.0.0.1/admin",
        "http://127.1/admin",
        "http://127.0.1/admin",
    ]

    for url in obfuscated_ips:
        with pytest.raises((ssrf_guard.UnsafeURL, ValueError)):
            await ssrf_guard.validate_initial_url(url)


@pytest.mark.asyncio
async def test_ssrf_validates_url_scheme():
    """只允许 HTTP/HTTPS 协议"""
    invalid_schemes = [
        "file:///etc/passwd",
        "ftp://internal.server/file",
        "gopher://internal:70/",
        "dict://internal:2628/",
        "jar:http://example.com!/",
    ]

    for url in invalid_schemes:
        with pytest.raises((ssrf_guard.UnsafeURL, ValueError)):
            await ssrf_guard.validate_initial_url(url)


@pytest.mark.asyncio
async def test_ssrf_enforces_timeout():
    """强制执行超时限制"""
    import httpx

    def mock_handler(request: Request) -> Response:
        raise httpx.ReadTimeout("Request timed out")

    transport = MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=transport)

    with patch.object(socket, "getaddrinfo") as mock_getaddrinfo:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 80))
        ]
        with pytest.raises(httpx.ReadTimeout):
            await ssrf_guard.fetch_url(client, "http://slow.example.com", max_redirects=5, max_bytes=1024*1024)


@pytest.mark.asyncio
async def test_ssrf_limits_response_size():
    """限制响应大小"""
    large_content = b"x" * (2 * 1024 * 1024)

    def mock_handler(request: Request) -> Response:
        response = Response(200, content=large_content)
        response.extensions = {"network_stream": FakeNetworkStream("8.8.8.8", 80)}
        return response

    import httpx
    transport = MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=transport)

    with patch.object(socket, "getaddrinfo") as mock_getaddrinfo:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 80))
        ]
        with pytest.raises(ssrf_guard.UnsafeURL):
            await ssrf_guard.fetch_url(client, "http://example.com/large.bin", max_redirects=5, max_bytes=1024*1024)


@pytest.mark.asyncio
async def test_import_douyin_video_ssrf_protection():
    """测试抖音视频导入的 SSRF 防护"""
    from app.imports.douyin.service import DouyinImportService
    from app.imports.douyin.models import ImportError

    service = DouyinImportService()

    with patch.object(ssrf_guard, "validate_initial_url", new_callable=AsyncMock) as mock_validate:
        mock_validate.side_effect = ssrf_guard.UnsafeURL("Private IP not allowed")

        malicious_urls = [
            "http://localhost:8000/admin",
            "http://192.168.1.1/router",
            "http://169.254.169.254/metadata",
        ]

        for url in malicious_urls:
            with pytest.raises(ImportError) as exc_info:
                await service.import_from_url(url)
            assert exc_info.value.code == "SSRF_BLOCKED"


@pytest.mark.asyncio
async def test_fetch_url_validates_all_redirects():
    """测试 fetch_url 验证每个重定向目标"""
    def mock_handler(request: Request) -> Response:
        url = str(request.url)
        if url == "http://evil.com/start":
            response = Response(302, headers={"Location": "http://192.168.1.1/admin"})
            response.extensions = {"network_stream": FakeNetworkStream("8.8.8.8", 80)}
            return response
        response = Response(200, content=b"OK")
        response.extensions = {"network_stream": FakeNetworkStream("8.8.8.8", 80)}
        return response

    import httpx
    transport = MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=transport)

    with patch.object(socket, "getaddrinfo") as mock_getaddrinfo:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 80))
        ]
        with pytest.raises(ssrf_guard.UnsafeURL):
            await ssrf_guard.fetch_url(client, "http://evil.com/start", max_redirects=5, max_bytes=1024*1024)


@pytest.mark.asyncio
async def test_fetch_url_enforces_max_redirects():
    """测试 fetch_url 强制执行重定向限制"""
    redirect_count = {"count": 0}

    def mock_handler(request: Request) -> Response:
        redirect_count["count"] += 1
        if redirect_count["count"] < 20:
            response = Response(302, headers={"Location": f"http://example.com/redirect{redirect_count['count']}"})
            response.extensions = {"network_stream": FakeNetworkStream("8.8.8.8", 80)}
            return response
        response = Response(200, content=b"Final")
        response.extensions = {"network_stream": FakeNetworkStream("8.8.8.8", 80)}
        return response

    import httpx
    transport = MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=transport)

    with patch.object(socket, "getaddrinfo") as mock_getaddrinfo:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 80))
        ]
        with pytest.raises(ssrf_guard.UnsafeURL):
            await ssrf_guard.fetch_url(client, "http://example.com/start", max_redirects=5, max_bytes=1024*1024)
