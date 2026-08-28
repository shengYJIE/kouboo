"""SSRF 防护测试"""
import pytest
from unittest.mock import patch
from fastapi import HTTPException

from app.services.ssrf_guard import is_ip_blocked, validate_url_for_import


def test_is_ip_blocked_localhost():
    """测试阻断本机地址"""
    assert is_ip_blocked("127.0.0.1") is True
    assert is_ip_blocked("127.0.0.2") is True
    assert is_ip_blocked("::1") is True


def test_is_ip_blocked_private_networks():
    """测试阻断私有网络"""
    assert is_ip_blocked("10.0.0.1") is True
    assert is_ip_blocked("172.16.0.1") is True
    assert is_ip_blocked("192.168.1.1") is True


def test_is_ip_blocked_link_local():
    """测试阻断链路本地地址"""
    assert is_ip_blocked("169.254.0.1") is True
    assert is_ip_blocked("fe80::1") is True


def test_is_ip_blocked_cloud_metadata():
    """测试阻断云元数据服务"""
    assert is_ip_blocked("169.254.169.254") is True
    assert is_ip_blocked("100.100.100.200") is True


def test_is_ip_blocked_public_ip():
    """测试允许公网地址"""
    assert is_ip_blocked("8.8.8.8") is False
    assert is_ip_blocked("1.1.1.1") is False
    assert is_ip_blocked("93.184.216.34") is False  # example.com


def test_validate_url_invalid_scheme():
    """测试阻断非 HTTP(S) 协议"""
    with pytest.raises(HTTPException) as exc_info:
        validate_url_for_import("file:///etc/passwd")
    assert exc_info.value.status_code == 400
    assert "不支持的协议" in exc_info.value.detail

    with pytest.raises(HTTPException) as exc_info:
        validate_url_for_import("ftp://example.com/file.txt")
    assert exc_info.value.status_code == 400


def test_validate_url_no_hostname():
    """测试阻断无主机名的 URL"""
    with pytest.raises(HTTPException) as exc_info:
        validate_url_for_import("http://")
    assert exc_info.value.status_code == 400
    assert "缺少主机名" in exc_info.value.detail


@patch("app.services.ssrf_guard.socket.gethostbyname")
def test_validate_url_blocked_ip(mock_gethostbyname):
    """测试阻断解析到私有 IP 的域名"""
    mock_gethostbyname.return_value = "127.0.0.1"

    with pytest.raises(HTTPException) as exc_info:
        validate_url_for_import("http://localhost/file.txt")
    assert exc_info.value.status_code == 403
    assert "禁止访问该 IP 地址" in exc_info.value.detail


@patch("app.services.ssrf_guard.socket.gethostbyname")
def test_validate_url_allowed(mock_gethostbyname):
    """测试允许公网 URL"""
    mock_gethostbyname.return_value = "93.184.216.34"  # example.com

    url = validate_url_for_import("https://example.com/file.mp3")
    assert url == "https://example.com/file.mp3"


@patch("app.services.ssrf_guard.socket.gethostbyname")
def test_validate_url_dns_resolution_error(mock_gethostbyname):
    """测试 DNS 解析失败"""
    import socket
    mock_gethostbyname.side_effect = socket.gaierror("Name or service not known")

    with pytest.raises(HTTPException) as exc_info:
        validate_url_for_import("http://nonexistent-domain-xyz123.com/file.txt")
    assert exc_info.value.status_code == 400
    assert "无法解析主机名" in exc_info.value.detail
