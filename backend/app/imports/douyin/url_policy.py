"""抖音 URL 策略和 SSRF 防护"""
import re
import ipaddress
from urllib.parse import urlparse
from typing import Optional


class SSRFError(Exception):
    """SSRF 安全错误"""
    pass


def extract_url_from_share_text(text: str) -> Optional[str]:
    """
    从分享文本中提取 URL

    Args:
        text: 分享文本

    Returns:
        提取的 URL，如果没有找到则返回 None

    Raises:
        ValueError: 如果 URL 使用非 HTTP(S) 协议
    """
    if not text or not text.strip():
        return None

    # 匹配 URL 模式
    # 支持：https://example.com, http://example.com, www.example.com, file://, ftp:// 等
    url_pattern = r'((?:https?|ftp|file|gopher|data)://[^\s，。！？一-鿿]+|(?:www\.)[^\s，。！？一-鿿]+)'
    matches = re.findall(url_pattern, text)

    if not matches:
        return None

    url = matches[0].rstrip('。，！？')  # 移除尾部中文标点

    # 检查协议
    if url.startswith(('ftp://', 'file://', 'gopher://', 'data:')):
        raise ValueError("仅支持 http/https 协议")

    # 如果没有协议，添加 http://
    if not url.startswith(('http://', 'https://')):
        url = 'http://' + url

    return url


def normalize_douyin_url(url: str) -> dict:
    """
    规范化抖音 URL

    Args:
        url: 原始 URL

    Returns:
        包含规范化信息的字典

    Raises:
        ValueError: 如果 URL 格式无效
    """
    parsed = urlparse(url)

    # 检查是否是短链接
    if 'v.douyin.com' in parsed.netloc:
        return {
            'platform': 'douyin',
            'requires_expansion': True,
            'short_url': url
        }

    # 匹配视频 ID：/video/数字ID
    video_id_match = re.search(r'/video/(\d+)', parsed.path)

    if not video_id_match:
        raise ValueError("无法识别的抖音 URL 格式")

    video_id = video_id_match.group(1)

    return {
        'platform': 'douyin',
        'video_id': video_id,
        'normalized_url': f'https://www.douyin.com/video/{video_id}',
        'requires_expansion': False
    }


def validate_url_safety(url: str) -> None:
    """
    验证 URL 安全性，防止 SSRF 攻击

    Args:
        url: 要验证的 URL

    Raises:
        SSRFError: 如果 URL 不安全
    """
    parsed = urlparse(url)
    hostname = parsed.hostname

    if not hostname:
        raise SSRFError("无效的 URL")

    # 尝试解析为 IP 地址
    try:
        ip = ipaddress.ip_address(hostname)

        # 检查云元数据地址（优先级最高，在其他检查之前）
        if str(ip) == '169.254.169.254':
            raise SSRFError("禁止访问云元数据服务")

        # 检查是否是本地地址
        if ip.is_loopback:
            raise SSRFError("禁止访问本地地址 (127.0.0.0/8, ::1)")

        # 检查是否是链路本地地址（在 is_private 之前，因为链路本地也会被标记为 private）
        if ip.is_link_local:
            raise SSRFError("禁止访问链路本地地址 (169.254.0.0/16, fe80::/10)")

        # 检查是否是私有网络 (RFC1918)
        if ip.is_private:
            raise SSRFError("禁止访问私有网络 (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16)")

    except ValueError:
        # 不是 IP 地址，是域名
        # 检查是否是 localhost 域名
        if hostname.lower() in ['localhost', 'localhost.localdomain']:
            raise SSRFError("禁止访问本地地址")

        # 可以添加更多域名黑名单检查
        pass


def expand_short_url(short_url: str, max_redirects: int = 10) -> str:
    """
    展开短链接

    Args:
        short_url: 短链接
        max_redirects: 最大重定向次数

    Returns:
        展开后的完整 URL

    Raises:
        ValueError: 如果重定向次数超过限制
        SSRFError: 如果重定向目标不安全
    """
    # 这个函数需要实际的 HTTP 请求来实现
    # 在实现中需要：
    # 1. 每次重定向后都验证目标 URL 的安全性
    # 2. 限制重定向次数
    # 3. 记录重定向链
    raise NotImplementedError("需要在服务层实现")
