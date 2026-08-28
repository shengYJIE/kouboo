"""SSRF 防护 - URL 导入安全检查"""
import ipaddress
from urllib.parse import urlparse, urljoin
from typing import Optional
import socket
from pathlib import Path

import httpx
from fastapi import HTTPException, status


# 禁止的 IP 范围
BLOCKED_IP_RANGES = [
    ipaddress.ip_network("0.0.0.0/8"),        # 本机
    ipaddress.ip_network("10.0.0.0/8"),       # 私有网络
    ipaddress.ip_network("127.0.0.0/8"),      # 环回
    ipaddress.ip_network("169.254.0.0/16"),   # 链路本地
    ipaddress.ip_network("172.16.0.0/12"),    # 私有网络
    ipaddress.ip_network("192.168.0.0/16"),   # 私有网络
    ipaddress.ip_network("224.0.0.0/4"),      # 组播
    ipaddress.ip_network("240.0.0.0/4"),      # 保留
    ipaddress.ip_network("::1/128"),          # IPv6 环回
    ipaddress.ip_network("fe80::/10"),        # IPv6 链路本地
    ipaddress.ip_network("fc00::/7"),         # IPv6 唯一本地
]

# 云元数据服务地址
CLOUD_METADATA_IPS = [
    ipaddress.ip_address("169.254.169.254"),  # AWS/阿里云/Azure
    ipaddress.ip_address("100.100.100.200"),  # 阿里云备用
]


class UnsafeURL(ValueError):
    """URL 不安全异常"""
    pass


def is_ip_blocked(ip_str: str) -> bool:
    """检查 IP 是否在黑名单中"""
    try:
        ip = ipaddress.ip_address(ip_str)

        # 检查云元数据服务
        if ip in CLOUD_METADATA_IPS:
            return True

        # 检查禁止的 IP 范围
        for blocked_range in BLOCKED_IP_RANGES:
            if ip in blocked_range:
                return True

        return False
    except ValueError:
        return True  # 无效 IP 视为阻断


def validate_url_for_import(url: str, max_redirects: int = 5) -> str:
    """
    验证 URL 是否安全（SSRF 防护）

    Args:
        url: 要验证的 URL
        max_redirects: 最大重定向次数

    Returns:
        最终的 URL（跟随重定向后）

    Raises:
        HTTPException: URL 不安全或无效
    """
    # 解析 URL
    parsed = urlparse(url)

    # 仅允许 HTTP(S) 协议
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的协议: {parsed.scheme}，仅允许 http/https"
        )

    # 检查主机名
    hostname = parsed.hostname
    if not hostname:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="无效的 URL: 缺少主机名"
        )

    # 解析主机名为 IP
    try:
        ip_str = socket.gethostbyname(hostname)
    except socket.gaierror:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"无法解析主机名: {hostname}"
        )

    # 检查 IP 是否在黑名单
    if is_ip_blocked(ip_str):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"禁止访问该 IP 地址: {ip_str}"
        )

    return url


def resolve_host(hostname: str) -> list[str]:
    """
    解析主机名为 IP 地址列表

    Args:
        hostname: 主机名

    Returns:
        去重的 IP 地址列表，保持稳定顺序

    Raises:
        UnsafeURL: 解析失败
    """
    try:
        # 获取所有 A/AAAA 记录
        addr_infos = socket.getaddrinfo(hostname, None, family=socket.AF_UNSPEC)

        # 提取 IP 地址并去重，保持稳定顺序
        seen = set()
        ips = []
        for info in addr_infos:
            ip_str = str(info[4][0])
            if ip_str not in seen:
                seen.add(ip_str)
                ips.append(ip_str)

        return ips
    except (socket.gaierror, socket.error) as e:
        raise UnsafeURL(f"无法解析主机名 {hostname}: {e}")


def _is_ip_unsafe(ip_str: str) -> bool:
    """检查 IP 是否不安全（内部使用）"""
    try:
        ip = ipaddress.ip_address(ip_str)

        # 检查云元数据服务
        if ip in CLOUD_METADATA_IPS:
            return True

        # 检查特殊地址
        if ip.is_private or ip.is_loopback or ip.is_link_local or \
           ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return True

        # 检查禁止的 IP 范围
        for blocked_range in BLOCKED_IP_RANGES:
            if ip in blocked_range:
                return True

        return False
    except ValueError:
        return True


async def validate_initial_url(url: str) -> str:
    """
    验证初始 URL 安全性

    Args:
        url: 待验证的 URL

    Returns:
        验证后的 URL

    Raises:
        UnsafeURL: URL 不安全
    """
    parsed = urlparse(url)

    # 仅允许 HTTP(S)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeURL(f"不支持的协议: {parsed.scheme}")

    hostname = parsed.hostname
    if not hostname:
        raise UnsafeURL("URL 缺少主机名")

    # 检查欺骗性主机名
    if '\x00' in hostname or not hostname.isascii():
        raise UnsafeURL(f"主机名包含非法字符: {hostname}")

    # 如果主机名是 IP 字面量，直接验证而不进行 DNS 解析
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        # 不是 IP 字面量，继续 DNS 解析
        pass
    else:
        # 是 IP 字面量，直接检查安全性
        if _is_ip_unsafe(hostname):
            raise UnsafeURL(f"IP 地址不安全: {hostname}")
        return url

    # 解析所有地址
    ips = resolve_host(hostname)

    # 检查所有解析的地址
    for ip_str in ips:
        if _is_ip_unsafe(ip_str):
            raise UnsafeURL(f"主机 {hostname} 解析到不安全的地址: {ip_str}")

    return url


async def validate_connected_peer(response: httpx.Response, hostname: str) -> None:
    """
    验证实际连接的对等端安全性

    Args:
        response: HTTP 响应对象
        hostname: 预期的主机名

    Raises:
        UnsafeURL: 对等端不安全
    """
    # 获取实际连接的地址
    network_stream = response.extensions.get("network_stream")
    if not network_stream:
        raise UnsafeURL("无法获取网络连接信息（失败关闭）")

    server_addr = network_stream.get_extra_info("server_addr")
    if not server_addr:
        raise UnsafeURL("无法获取服务器地址（失败关闭）")

    peer_ip, peer_port = server_addr[0], server_addr[1]

    # 检查对等端是否安全
    if _is_ip_unsafe(peer_ip):
        raise UnsafeURL(f"实际连接到不安全的地址: {peer_ip}")

async def fetch_url(
    client: httpx.AsyncClient,
    url: str,
    max_redirects: int = 5,
    max_bytes: int = 10 * 1024 * 1024,  # 10MB
    **request_kwargs
) -> httpx.Response:
    """
    安全地获取 URL，带 SSRF 防护

    Args:
        client: httpx 客户端
        url: 目标 URL
        max_redirects: 最大重定向次数
        max_bytes: 最大响应大小（字节）
        **request_kwargs: 传递给 client.request 的额外参数

    Returns:
        缓冲的响应对象

    Raises:
        UnsafeURL: URL 不安全
        httpx.ReadTimeout: 读取超时
        httpx.RequestError: 请求错误
    """
    # 验证初始 URL
    await validate_initial_url(url)

    redirect_count = 0
    current_url = url

    while True:
        parsed = urlparse(current_url)
        hostname = parsed.hostname
        if hostname is None:
            raise UnsafeURL("URL missing hostname")

        # 发送请求（手动重定向）
        response = await client.request(
            method=request_kwargs.pop("method", "GET"),
            url=current_url,
            follow_redirects=False,
            **request_kwargs
        )

        # 验证连接的对等端
        await validate_connected_peer(response, hostname)

        # 检查是否为重定向
        if response.status_code not in (301, 302, 303, 307, 308):
            # 非重定向，读取响应体
            content = b""
            async for chunk in response.aiter_bytes():
                content += chunk
                if len(content) > max_bytes:
                    raise UnsafeURL(f"响应大小超过限制: {max_bytes} 字节")

            # 构建缓冲的响应
            buffered_response = httpx.Response(
                status_code=response.status_code,
                headers=response.headers,
                content=content,
                request=response.request,
                extensions=response.extensions
            )

            return buffered_response

        # 处理重定向
        if redirect_count >= max_redirects:
            raise UnsafeURL(f"重定向次数超过限制: {max_redirects}")

        location = response.headers.get("Location")
        if not location:
            raise UnsafeURL("重定向响应缺少 Location 头")

        # 处理相对重定向
        next_url = urljoin(current_url, location)

        # 验证重定向目标
        await validate_initial_url(next_url)

        current_url = next_url
        redirect_count += 1


async def download_to_file(
    client: httpx.AsyncClient,
    url: str,
    destination: Path,
    *,
    max_redirects: int = 5,
    max_bytes: int = 512 * 1024 * 1024,
    headers: dict[str, str] | None = None,
) -> int:
    """Stream a public URL to disk while validating every connection."""
    await validate_initial_url(url)
    current_url = url
    redirect_count = 0

    try:
        while True:
            hostname = urlparse(current_url).hostname
            if hostname is None:
                raise UnsafeURL("URL missing hostname")

            async with client.stream(
                "GET",
                current_url,
                headers=headers,
                follow_redirects=False,
            ) as response:
                await validate_connected_peer(response, hostname)
                if response.status_code in (301, 302, 303, 307, 308):
                    if redirect_count >= max_redirects:
                        raise UnsafeURL(f"重定向次数超过限制: {max_redirects}")
                    location = response.headers.get("Location")
                    if not location:
                        raise UnsafeURL("重定向响应缺少 Location 头")
                    current_url = urljoin(current_url, location)
                    await validate_initial_url(current_url)
                    redirect_count += 1
                    continue

                response.raise_for_status()
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) > max_bytes:
                    raise UnsafeURL(f"响应大小超过限制: {max_bytes} 字节")

                destination.parent.mkdir(parents=True, exist_ok=True)
                total = 0
                with destination.open("wb") as output:
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise UnsafeURL(f"响应大小超过限制: {max_bytes} 字节")
                        output.write(chunk)
                return total
    except Exception:
        destination.unlink(missing_ok=True)
        raise
