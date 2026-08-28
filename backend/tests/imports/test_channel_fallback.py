"""抖音解析通道切换测试"""
import httpx
import pytest
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch, MagicMock
from app.imports.douyin.service import DouyinImportService, ImportResult, ImportError
from app.services import ssrf_guard


@pytest.fixture(autouse=True)
def mock_ssrf_validation(monkeypatch):
    """全局 SSRF 验证 mock - 所有测试自动使用"""
    async def allow_all_urls(url):
        return url

    monkeypatch.setattr(
        'app.imports.douyin.service.ssrf_guard.validate_initial_url',
        allow_all_urls
    )


@pytest.fixture
def import_service():
    """创建导入服务实例"""
    return DouyinImportService()


class TestChannelFallback:
    @pytest.mark.asyncio
    async def test_expand_short_url_requests_identity_encoding(self, import_service):
        with patch(
            "app.imports.douyin.service.ssrf_guard.fetch_url",
            new_callable=AsyncMock,
        ) as mock_fetch:
            mock_fetch.return_value = MagicMock(
                url="https://www.douyin.com/video/7672355797250344649"
            )

            expanded = await import_service._expand_short_url(
                "https://v.douyin.com/R9uHcbwdh_0/"
            )

        assert expanded == "https://www.douyin.com/video/7672355797250344649"
        assert mock_fetch.await_args.kwargs["headers"] == {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; Mobile)",
            "Accept-Encoding": "identity",
        }

    @pytest.mark.asyncio
    async def test_expand_short_url_follows_multihop_with_identity_encoding(
        self, import_service
    ):
        requests = []

        def handler(request):
            requests.append(request)
            url = str(request.url)
            if url == "https://v.douyin.com/R9uHcbwdh_0/":
                return httpx.Response(
                    302,
                    headers={
                        "Location": (
                            "https://www.iesdouyin.com/share/video/"
                            "7672355797250344649/"
                        )
                    },
                )
            if url.startswith("https://www.iesdouyin.com/share/video/"):
                return httpx.Response(
                    302,
                    headers={
                        "Location": (
                            "https://www.douyin.com/video/7672355797250344649"
                        )
                    },
                )
            return httpx.Response(200, content=b"final")

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with (
            patch(
                "app.imports.douyin.service.httpx.AsyncClient",
                return_value=client,
            ),
            patch(
                "app.imports.douyin.service.ssrf_guard.validate_connected_peer",
                new_callable=AsyncMock,
            ),
        ):
            expanded = await import_service._expand_short_url(
                "https://v.douyin.com/R9uHcbwdh_0/"
            )

        assert expanded == "https://www.douyin.com/video/7672355797250344649"
        assert len(requests) == 3
        assert [request.headers["Accept-Encoding"] for request in requests] == [
            "identity",
            "identity",
            "identity",
        ]

    """通道回退测试"""

    @pytest.mark.asyncio
    async def test_primary_channel_success(self, import_service):
        """主通道成功"""
        mock_result = ImportResult(
            video_id="7123456789012345678",
            title="测试视频",
            video_url="https://example.com/video.mp4",
            cover_url="https://example.com/cover.jpg",
            description="测试描述",
            author="测试作者",
            duration=30.5,
            channel_used="primary"
        )

        with patch.object(import_service, '_parse_via_primary', return_value=mock_result):
            result = await import_service.import_from_url("https://www.douyin.com/video/7123456789012345678")
            assert result.channel_used == "primary"
            assert result.video_id == "7123456789012345678"

    @pytest.mark.asyncio
    async def test_fallback_to_ytdlp(self, import_service):
        """主通道失败，回退到 yt-dlp"""
        mock_result = ImportResult(
            video_id="7123456789012345678",
            title="测试视频",
            video_url="https://example.com/video.mp4",
            cover_url="https://example.com/cover.jpg",
            description="测试描述",
            author="测试作者",
            duration=30.5,
            channel_used="ytdlp"
        )

        async def primary_fails(*args, **kwargs):
            raise ImportError("PRIMARY_PARSE_FAILED", "解析失败")

        with patch.object(import_service, '_parse_via_primary', side_effect=primary_fails):
            with patch.object(import_service, '_parse_via_ytdlp', return_value=mock_result):
                result = await import_service.import_from_url("https://www.douyin.com/video/7123456789012345678")
                assert result.channel_used == "ytdlp"

    @pytest.mark.asyncio
    async def test_both_channels_fail(self, import_service):
        """两个通道都失败"""
        async def primary_fails(*args, **kwargs):
            raise ImportError("PRIMARY_PARSE_FAILED", "主通道解析失败")

        async def ytdlp_fails(*args, **kwargs):
            raise ImportError("YTDLP_FAILED", "yt-dlp 解析失败")

        with patch.object(import_service, '_parse_via_primary', side_effect=primary_fails):
            with patch.object(import_service, '_parse_via_ytdlp', side_effect=ytdlp_fails):
                with pytest.raises(ImportError, match="所有通道均失败"):
                    await import_service.import_from_url("https://www.douyin.com/video/7123456789012345678")

    @pytest.mark.asyncio
    async def test_private_video_error(self, import_service):
        """私密视频错误"""
        async def private_video_error(*args, **kwargs):
            raise ImportError("VIDEO_PRIVATE", "视频已设为私密")

        with patch.object(import_service, '_parse_via_primary', side_effect=private_video_error):
            with pytest.raises(ImportError) as exc_info:
                await import_service.import_from_url("https://www.douyin.com/video/7123456789012345678")

            assert exc_info.value.code == "VIDEO_PRIVATE"

    @pytest.mark.asyncio
    async def test_deleted_video_error(self, import_service):
        """已删除视频错误"""
        async def deleted_video_error(*args, **kwargs):
            raise ImportError("VIDEO_NOT_FOUND", "视频已被删除")

        with patch.object(import_service, '_parse_via_primary', side_effect=deleted_video_error):
            with pytest.raises(ImportError) as exc_info:
                await import_service.import_from_url("https://www.douyin.com/video/7123456789012345678")

            assert exc_info.value.code == "VIDEO_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_geo_restricted_error(self, import_service):
        """地区限制错误"""
        async def geo_error(*args, **kwargs):
            raise ImportError("GEO_RESTRICTED", "视频仅限特定地区")

        with patch.object(import_service, '_parse_via_primary', side_effect=geo_error):
            with pytest.raises(ImportError) as exc_info:
                await import_service.import_from_url("https://www.douyin.com/video/7123456789012345678")

            assert exc_info.value.code == "GEO_RESTRICTED"

    @pytest.mark.asyncio
    async def test_timeout_error(self, import_service):
        """超时错误 - 两个通道都超时会返回 ALL_CHANNELS_FAILED"""
        async def timeout_error(*args, **kwargs):
            raise ImportError("TIMEOUT", "请求超时", retryable=True)

        with patch.object(import_service, '_parse_via_primary', side_effect=timeout_error):
            with patch.object(import_service, '_parse_via_ytdlp', side_effect=timeout_error):
                with pytest.raises(ImportError) as exc_info:
                    await import_service.import_from_url("https://www.douyin.com/video/7123456789012345678")

                assert exc_info.value.code == "ALL_CHANNELS_FAILED"
                assert "请求超时" in exc_info.value.message


class TestPrimaryChannelParsing:
    """主通道解析测试（使用 fixtures）"""

    @pytest.mark.asyncio
    async def test_parse_public_share_router_data(self, import_service):
        html_fixture = """
        <html><body><script>
        window._ROUTER_DATA = {"loaderData":{"video_(id)/page":{
          "videoInfoRes":{"item_list":[{
            "aweme_id":"6982497745948921092",
            "desc":"公开口播样本",
            "author":{"nickname":"测试作者"},
            "video":{
              "play_addr":{"url_list":["https://example.com/video.mp4"]},
              "cover":{"url_list":["https://example.com/cover.jpg"]},
              "duration":42000
            }
          }]}
        }}};
        </script></body></html>
        """

        with patch(
            "app.imports.douyin.service.ssrf_guard.fetch_url",
            new_callable=AsyncMock,
        ) as mock_fetch:
            mock_response = MagicMock(text=html_fixture, status_code=200)
            mock_fetch.return_value = mock_response

            result = await import_service._parse_via_primary(
                "https://www.douyin.com/video/6982497745948921092"
            )

        assert mock_fetch.await_args.args[1] == (
            "https://www.iesdouyin.com/share/video/6982497745948921092/"
        )
        assert mock_fetch.await_args.kwargs["headers"]["Accept-Encoding"] == "identity"
        assert result.video_id == "6982497745948921092"
        assert result.video_url == "https://example.com/video.mp4"
        assert result.duration == 42.0
        assert result.channel_used == "primary"

    @pytest.mark.asyncio
    async def test_parse_falls_back_to_mobile_share_page(self, import_service):
        html_fixture = """
        <script>window._ROUTER_DATA = {"loaderData":{"video_(id)/page":{
          "videoInfoRes":{"item_list":[{"aweme_id":"6982497745948921092",
          "desc":"公开口播样本","video":{"play_addr":{"url_list":["https://example.com/video.mp4"]},
          "cover":{"url_list":["https://example.com/cover.jpg"]},"duration":42000}}]}}}};</script>
        """

        with patch(
            "app.imports.douyin.service.ssrf_guard.fetch_url",
            new_callable=AsyncMock,
        ) as mock_fetch:
            mock_fetch.side_effect = [
                MagicMock(text="<html>challenge</html>", status_code=200),
                MagicMock(text=html_fixture, status_code=200),
            ]

            result = await import_service._parse_via_primary(
                "https://www.douyin.com/video/6982497745948921092"
            )

        assert mock_fetch.await_args_list[1].args[1] == (
            "https://m.douyin.com/share/video/6982497745948921092"
        )
        assert result.video_id == "6982497745948921092"
        assert result.channel_used == "primary"

    @pytest.mark.asyncio
    async def test_parse_tries_public_share_hosts_with_a_bounded_fallback(self, import_service):
        html_fixture = """
        <script>window._ROUTER_DATA = {"loaderData":{"video_(id)/page":{
          "videoInfoRes":{"item_list":[{"aweme_id":"6982497745948921092",
          "desc":"公开口播样本","video":{"play_addr":{"url_list":["https://example.com/video.mp4"]},
          "cover":{"url_list":["https://example.com/cover.jpg"]},"duration":42000}}]}}}};</script>
        """

        with patch(
            "app.imports.douyin.service.ssrf_guard.fetch_url",
            new_callable=AsyncMock,
        ) as mock_fetch:
            mock_fetch.side_effect = [
                MagicMock(text="<html>challenge</html>", status_code=200),
                MagicMock(text="<html>challenge</html>", status_code=200),
                MagicMock(text=html_fixture, status_code=200),
            ]

            result = await import_service._parse_via_primary(
                "https://www.douyin.com/video/6982497745948921092"
            )

        assert mock_fetch.await_args_list[2].args[1] == (
            "https://www.douyin.com/share/video/6982497745948921092"
        )
        assert result.video_id == "6982497745948921092"

    @pytest.mark.asyncio
    async def test_parse_continues_to_next_host_after_dns_peer_rotation(self, import_service):
        html_fixture = """
        <script>window._ROUTER_DATA = {"loaderData":{"video_(id)/page":{
          "videoInfoRes":{"item_list":[{"aweme_id":"6982497745948921092",
          "desc":"公开口播样本","video":{"play_addr":{"url_list":["https://example.com/video.mp4"]},
          "cover":{"url_list":["https://example.com/cover.jpg"]},"duration":42000}}]}}}};</script>
        """

        with patch(
            "app.imports.douyin.service.ssrf_guard.fetch_url",
            new_callable=AsyncMock,
        ) as mock_fetch:
            mock_fetch.side_effect = [
                MagicMock(text="<html>challenge</html>", status_code=200),
                ssrf_guard.UnsafeURL("peer changed during DNS rotation"),
                MagicMock(text=html_fixture, status_code=200),
            ]

            result = await import_service._parse_via_primary(
                "https://www.douyin.com/video/6982497745948921092"
            )

        assert result.video_id == "6982497745948921092"

    @pytest.mark.asyncio
    async def test_parse_html_response(self, import_service):
        """解析 HTML 响应"""
        html_fixture = """
        <!DOCTYPE html>
        <html>
        <head>
            <script id="RENDER_DATA" type="application/json">
            {
                "video": {
                    "id": "7123456789012345678",
                    "desc": "测试视频描述",
                    "author": {"nickname": "测试作者"},
                    "video": {
                        "playAddr": "https://example.com/video.mp4",
                        "cover": "https://example.com/cover.jpg",
                        "duration": 30
                    }
                }
            }
            </script>
        </head>
        </html>
        """

        with patch('app.imports.douyin.service.ssrf_guard.fetch_url', new_callable=AsyncMock) as mock_fetch:
            mock_response = MagicMock()
            mock_response.text = html_fixture
            mock_response.status_code = 200
            mock_fetch.return_value = mock_response

            result = await import_service._parse_via_primary("https://www.douyin.com/video/7123456789012345678")

            assert result.video_id == "7123456789012345678"
            assert result.title == "测试视频描述"
            assert result.author == "测试作者"

    @pytest.mark.asyncio
    async def test_parse_missing_video_data(self, import_service):
        """HTML 中缺少视频数据"""
        html_fixture = """
        <!DOCTYPE html>
        <html>
        <head></head>
        <body>No video data</body>
        </html>
        """

        with patch('app.imports.douyin.service.ssrf_guard.fetch_url', new_callable=AsyncMock) as mock_fetch:
            mock_response = MagicMock()
            mock_response.text = html_fixture
            mock_response.status_code = 200
            mock_fetch.return_value = mock_response

            with pytest.raises(ImportError, match="PRIMARY_PARSE_FAILED"):
                await import_service._parse_via_primary("https://www.douyin.com/video/7123456789012345678")

    @pytest.mark.asyncio
    async def test_parse_challenge_page_reports_cookie_required(self, import_service):
        html_fixture = "<html><script>TTGCaptcha.init({});</script>verify captcha</html>"
        with patch('app.imports.douyin.service.ssrf_guard.fetch_url', new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = MagicMock(text=html_fixture, status_code=200)
            with pytest.raises(ImportError) as exc_info:
                await import_service._parse_via_primary(
                    "https://www.douyin.com/video/7123456789012345678"
                )
        assert exc_info.value.code == "COOKIES_REQUIRED"

    @pytest.mark.asyncio
    async def test_parse_nested_router_video_payload(self, import_service):
        payload = {
            "loaderData": {"video_(id)/page": {"data": {
                "aweme_detail": {
                    "aweme_id": "7123456789012345678",
                    "desc": "嵌套口播文案",
                    "author": {"nickname": "作者"},
                    "video": {
                        "play_addr": {"url_list": ["https://example.com/video.mp4"]},
                        "cover": {"url_list": ["https://example.com/cover.jpg"]},
                        "duration": 12000,
                    },
                }
            }}}
        }
        html_fixture = f"<script>window._ROUTER_DATA = {json.dumps(payload, ensure_ascii=False)};</script>"
        with patch('app.imports.douyin.service.ssrf_guard.fetch_url', new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = MagicMock(text=html_fixture, status_code=200)
            result = await import_service._parse_via_primary(
                "https://www.douyin.com/video/7123456789012345678"
            )
        assert result.description == "嵌套口播文案"
        assert result.video_url == "https://example.com/video.mp4"


class TestYtdlpChannel:
    """yt-dlp 通道测试"""

    @pytest.mark.asyncio
    async def test_ytdlp_success(self, import_service):
        """yt-dlp 成功解析"""
        mock_ytdlp_result = {
            'id': '7123456789012345678',
            'title': '测试视频',
            'url': 'https://example.com/video.mp4',
            'thumbnail': 'https://example.com/cover.jpg',
            'description': '测试描述',
            'uploader': '测试作者',
            'duration': 30.5
        }

        with patch('yt_dlp.YoutubeDL') as mock_ytdlp:
            mock_ytdlp.return_value.__enter__.return_value.extract_info.return_value = mock_ytdlp_result

            result = await import_service._parse_via_ytdlp("https://www.douyin.com/video/7123456789012345678")

            assert result.video_id == "7123456789012345678"
            assert result.title == "测试视频"
            assert result.channel_used == "ytdlp"

    @pytest.mark.asyncio
    async def test_ytdlp_not_installed(self, import_service):
        """yt-dlp 未安装"""
        # 使用 ModuleNotFoundError 而不是自定义 ImportError
        with patch('builtins.__import__', side_effect=ModuleNotFoundError("No module named 'yt_dlp'")):
            with pytest.raises(ImportError, match="YTDLP_NOT_AVAILABLE"):
                await import_service._parse_via_ytdlp("https://www.douyin.com/video/7123456789012345678")

    @pytest.mark.asyncio
    async def test_ytdlp_fresh_cookie_error_is_structured(self, import_service):
        with patch('yt_dlp.YoutubeDL') as mock_ytdlp:
            mock_ytdlp.return_value.__enter__.return_value.extract_info.side_effect = Exception(
                "Fresh cookies (not necessarily logged in) are needed"
            )
            with pytest.raises(ImportError) as exc_info:
                await import_service._parse_via_ytdlp(
                    "https://www.douyin.com/video/7123456789012345678"
                )
        assert exc_info.value.code == "COOKIES_REQUIRED"

    @pytest.mark.asyncio
    async def test_ytdlp_reads_configured_cookie_file(self, import_service, tmp_path, monkeypatch):
        cookie_file = tmp_path / "cookies.txt"
        cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
        cookie_file.chmod(0o600)
        monkeypatch.setenv("DOUYIN_COOKIES_FILE", str(cookie_file))
        mock_ytdlp_result = {
            'id': '7123456789012345678',
            'title': '测试视频',
            'url': 'https://example.com/video.mp4',
            'thumbnail': 'https://example.com/cover.jpg',
            'duration': 30,
        }
        with patch('yt_dlp.YoutubeDL') as mock_ytdlp:
            mock_ytdlp.return_value.__enter__.return_value.extract_info.return_value = mock_ytdlp_result
            await import_service._parse_via_ytdlp(
                "https://www.douyin.com/video/7123456789012345678"
            )
        configured_path = mock_ytdlp.call_args.args[0]['cookiefile']
        assert configured_path != str(cookie_file)
        assert not Path(configured_path).exists()
        assert cookie_file.read_text(encoding="utf-8") == "# Netscape HTTP Cookie File\n"
