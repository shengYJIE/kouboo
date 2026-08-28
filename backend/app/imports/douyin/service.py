"""抖音导入服务"""
import re
import json
import logging
import os
import shutil
from tempfile import NamedTemporaryFile
from pathlib import Path
from typing import Optional
import httpx
from bs4 import BeautifulSoup

from app.services import ssrf_guard
from .models import ImportResult, ImportError, ERROR_CODES
from .url_policy import (
    extract_url_from_share_text,
    normalize_douyin_url,
)


logger = logging.getLogger(__name__)


def _find_video_payload(value: object) -> dict:
    if isinstance(value, dict):
        if any(key in value for key in ("aweme_id", "awemeId")) and isinstance(value.get("video"), dict):
            return value
        for child in value.values():
            found = _find_video_payload(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_video_payload(child)
            if found:
                return found
    return {}


def _is_challenge_page(html: str) -> bool:
    lowered = html.lower()
    return any(marker in lowered for marker in (
        "ttgcaptcha", "verifycenter", "argussecurityplugin", "bdms",
        "fresh cookies", "captcha",
    ))


class DouyinImportService:
    """抖音导入服务"""

    def __init__(self, timeout: int = 30, max_redirects: int = 10):
        self.timeout = timeout
        self.max_redirects = max_redirects

    async def import_from_url(self, url: str) -> ImportResult:
        """
        从 URL 导入视频

        Args:
            url: 抖音视频 URL

        Returns:
            导入结果

        Raises:
            ImportError: 导入失败
        """
        # 验证初始 URL 安全性
        try:
            await ssrf_guard.validate_initial_url(url)
        except ssrf_guard.UnsafeURL as e:
            raise ImportError("SSRF_BLOCKED", str(e))

        # 规范化 URL
        try:
            normalized = normalize_douyin_url(url)
        except ValueError as e:
            raise ImportError("INVALID_URL", str(e))

        # 如果是短链接，需要先展开
        if normalized.get('requires_expansion'):
            url = await self._expand_short_url(normalized['short_url'])
            normalized = normalize_douyin_url(url)

        video_id = normalized['video_id']
        normalized_url = normalized['normalized_url']

        # 尝试主通道
        try:
            logger.info(f"尝试主通道解析: {video_id}")
            result = await self._parse_via_primary(normalized_url)
            return result
        except ImportError as e:
            logger.warning(f"主通道失败: {e.code} - {e.message}")

            # 如果是明确的不可重试错误，直接抛出
            if e.code in ['VIDEO_NOT_FOUND', 'VIDEO_PRIVATE', 'GEO_RESTRICTED']:
                raise

            # 尝试 yt-dlp 备用通道
            try:
                logger.info(f"切换到 yt-dlp 备用通道: {video_id}")
                result = await self._parse_via_ytdlp(normalized_url)
                return result
            except ImportError as ytdlp_error:
                logger.error(f"yt-dlp 通道也失败: {ytdlp_error.code}")
                if e.code == "COOKIES_REQUIRED" and ytdlp_error.code == "COOKIES_REQUIRED":
                    raise ImportError("COOKIES_REQUIRED", "抖音要求新鲜 Cookie，无法匿名解析")
                raise ImportError(
                    "ALL_CHANNELS_FAILED",
                    f"所有通道均失败。主通道: {e.message}; yt-dlp: {ytdlp_error.message}",
                )

    async def _expand_short_url(self, short_url: str) -> str:
        """展开短链接"""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await ssrf_guard.fetch_url(
                    client,
                    short_url,
                    max_redirects=self.max_redirects,
                    headers={
                        'User-Agent': 'Mozilla/5.0 (Linux; Android 13; Mobile)',
                        'Accept-Encoding': 'identity',
                    },
                )
                # 返回最终 URL
                return str(response.url)
            except ssrf_guard.UnsafeURL as e:
                raise ImportError("SSRF_BLOCKED", f"短链接不安全: {e}")
            except httpx.TimeoutException:
                raise ImportError("TIMEOUT", "展开短链接超时", retryable=True)
            except httpx.RequestError as e:
                raise ImportError("NETWORK_ERROR", f"网络错误: {e}", retryable=True)

    async def _parse_via_primary(self, url: str) -> ImportResult:
        """
        通过主解析器解析

        Args:
            url: 规范化的视频 URL

        Returns:
            导入结果

        Raises:
            ImportError: 解析失败
        """
        try:
            video_id_match = re.search(r"/video/(\d+)", url)
            request_url = (
                f"https://www.iesdouyin.com/share/video/{video_id_match.group(1)}/"
                if video_id_match
                else url
            )
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await ssrf_guard.fetch_url(
                    client,
                    request_url,
                    headers={
                        'User-Agent': 'Mozilla/5.0 (Linux; Android 13; Mobile)',
                        'Accept-Encoding': 'identity',
                    }
                )

                if response.status_code == 404:
                    raise ImportError("VIDEO_NOT_FOUND", "视频不存在或已被删除")

                if response.status_code != 200:
                    raise ImportError("PRIMARY_PARSE_FAILED", f"HTTP {response.status_code}")

                # 解析 HTML
                html = response.text
                soup = BeautifulSoup(html, 'html.parser')
                challenge_page = _is_challenge_page(html)

                router_match = re.search(r"window\._ROUTER_DATA\s*=\s*", html)
                if not router_match and video_id_match:
                    for fallback_url in (
                        f"https://m.douyin.com/share/video/{video_id_match.group(1)}",
                        f"https://www.douyin.com/share/video/{video_id_match.group(1)}",
                    ):
                        try:
                            response = await ssrf_guard.fetch_url(
                                client,
                                fallback_url,
                                headers={
                                    'User-Agent': 'Mozilla/5.0 (Linux; Android 13; Mobile)',
                                    'Accept-Encoding': 'identity',
                                }
                            )
                        except ssrf_guard.UnsafeURL:
                            continue
                        if response.status_code == 404:
                            raise ImportError("VIDEO_NOT_FOUND", "视频不存在或已被删除")
                        if response.status_code != 200:
                            continue
                        html = response.text
                        soup = BeautifulSoup(html, 'html.parser')
                        challenge_page = challenge_page or _is_challenge_page(html)
                        router_match = re.search(r"window\._ROUTER_DATA\s*=\s*", html)
                        if router_match:
                            break
                if challenge_page and not router_match:
                    raise ImportError(
                        "COOKIES_REQUIRED",
                        "抖音返回风控验证页，需要新鲜 Cookie；请稍后重试或改用本地视频",
                    )
                if router_match:
                    try:
                        data, _ = json.JSONDecoder().raw_decode(html[router_match.end():])
                    except json.JSONDecodeError:
                        raise ImportError("PRIMARY_PARSE_FAILED", "JSON 解析失败")
                    video_data = _find_video_payload(data)
                    video_info = video_data.get('video', {})
                    video_id = video_data.get('aweme_id') or video_data.get('awemeId')
                    video_url = (video_info.get('play_addr', {}).get('url_list') or [None])[0]
                    cover_url = (video_info.get('cover', {}).get('url_list') or [None])[0]
                    duration = float(video_info.get('duration', 0))
                    if duration > 1000:
                        duration /= 1000
                else:
                    script_tag = soup.find('script', {'id': 'RENDER_DATA'})
                    if not script_tag:
                        raise ImportError("PRIMARY_PARSE_FAILED", "未找到视频数据")
                    try:
                        if script_tag.string is None:
                            raise ImportError("PRIMARY_PARSE_FAILED", "JSON data is empty")
                        data = json.loads(script_tag.string)
                    except json.JSONDecodeError:
                        raise ImportError("PRIMARY_PARSE_FAILED", "JSON 解析失败")
                    video_data = data.get('video', {})
                    video_info = video_data.get('video', {})
                    video_id = video_data.get('id')
                    video_url = video_info.get('playAddr')
                    cover_url = video_info.get('cover')
                    duration = float(video_info.get('duration', 0))

                if not video_data:
                    if challenge_page:
                        raise ImportError(
                            "COOKIES_REQUIRED",
                            "抖音返回风控验证页，需要新鲜 Cookie；请稍后重试或改用本地视频",
                        )
                    raise ImportError("PRIMARY_PARSE_FAILED", "视频数据为空")

                title = video_data.get('desc', '未命名视频')
                author_data = video_data.get('author', {})
                author = author_data.get('nickname')

                if not video_url:
                    raise ImportError("PRIMARY_PARSE_FAILED", "未找到视频播放地址")
                video_id = str(video_id or "")
                if not video_id:
                    raise ImportError("PRIMARY_PARSE_FAILED", "未找到视频 ID")

                # 验证提取的 URL 安全性
                try:
                    await ssrf_guard.validate_initial_url(video_url)
                    if cover_url:
                        await ssrf_guard.validate_initial_url(cover_url)
                except ssrf_guard.UnsafeURL as e:
                    raise ImportError("SSRF_BLOCKED", f"提取的媒体 URL 不安全: {e}")

                return ImportResult(
                    video_id=video_id,
                    title=title,
                    video_url=video_url,
                    cover_url=cover_url,
                    description=title,
                    author=author,
                    duration=duration,
                    channel_used="primary"
                )

        except ssrf_guard.UnsafeURL as e:
            raise ImportError("SSRF_BLOCKED", str(e))
        except httpx.TimeoutException:
            raise ImportError("TIMEOUT", "请求超时", retryable=True)
        except httpx.RequestError as e:
            raise ImportError("PRIMARY_PARSE_FAILED", f"网络错误: {e}", retryable=True)

    async def _parse_via_ytdlp(self, url: str) -> ImportResult:
        """
        通过 yt-dlp 解析

        Args:
            url: 视频 URL

        Returns:
            导入结果

        Raises:
            ImportError: 解析失败
        """
        try:
            import yt_dlp
        except ModuleNotFoundError:
            raise ImportError("YTDLP_NOT_AVAILABLE", "yt-dlp 未安装")

        # 验证 yt-dlp 输入 URL
        try:
            await ssrf_guard.validate_initial_url(url)
        except ssrf_guard.UnsafeURL as e:
            raise ImportError("SSRF_BLOCKED", f"yt-dlp 输入 URL 不安全: {e}")

        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': False,
            'http_headers': {
                'User-Agent': 'Mozilla/5.0 (Linux; Android 13; Mobile)',
                'Referer': 'https://www.douyin.com/',
            },
        }
        cookie_file = os.getenv("DOUYIN_COOKIES_FILE", "").strip()
        temporary_cookie_file: str | None = None
        if cookie_file:
            path = Path(cookie_file)
            if not path.is_file():
                raise ImportError("COOKIES_REQUIRED", "抖音 Cookie 文件不存在")
            with NamedTemporaryFile(prefix="douyin-cookies-", suffix=".txt", delete=False) as temporary:
                temporary_cookie_file = temporary.name
            shutil.copyfile(path, temporary_cookie_file)
            ydl_opts['cookiefile'] = temporary_cookie_file

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)

                video_url = info.get('url', '')
                thumbnail_url = info.get('thumbnail', '')

                # 验证返回的媒体 URL
                try:
                    if video_url:
                        await ssrf_guard.validate_initial_url(video_url)
                    if thumbnail_url:
                        await ssrf_guard.validate_initial_url(thumbnail_url)
                except ssrf_guard.UnsafeURL as e:
                    raise ImportError("SSRF_BLOCKED", f"yt-dlp 返回的媒体 URL 不安全: {e}")

                return ImportResult(
                    video_id=info.get('id', ''),
                    title=info.get('title', '未命名视频'),
                    video_url=video_url,
                    cover_url=thumbnail_url,
                    description=info.get('description'),
                    author=info.get('uploader'),
                    duration=float(info.get('duration', 0)),
                    channel_used="ytdlp"
                )

        except Exception as e:
            error_msg = str(e).lower()

            if 'private' in error_msg or 'permission' in error_msg:
                raise ImportError("VIDEO_PRIVATE", "视频已设为私密，建议：直接上传视频文件")
            elif 'not found' in error_msg or '404' in error_msg:
                raise ImportError("VIDEO_NOT_FOUND", "视频不存在或已被删除")
            elif 'geo' in error_msg or 'region' in error_msg:
                raise ImportError("GEO_RESTRICTED", "视频仅限特定地区访问")
            elif 'fresh cookies' in error_msg or 'captcha' in error_msg or 'verify' in error_msg:
                raise ImportError("COOKIES_REQUIRED", "抖音要求新鲜 Cookie，无法匿名解析")
            else:
                raise ImportError("YTDLP_FAILED", f"yt-dlp 解析失败: {e}")
        finally:
            if temporary_cookie_file:
                Path(temporary_cookie_file).unlink(missing_ok=True)
