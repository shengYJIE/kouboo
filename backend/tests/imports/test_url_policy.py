"""抖音 URL 策略和 SSRF 防护测试"""
import pytest
from app.imports.douyin.url_policy import (
    extract_url_from_share_text,
    normalize_douyin_url,
    validate_url_safety,
    SSRFError,
)


class TestURLExtraction:
    """URL 提取测试"""

    def test_extract_http_url(self):
        """从分享文本中提取 HTTP URL"""
        text = "看看这个视频 https://www.douyin.com/video/1234567890 很有趣"
        url = extract_url_from_share_text(text)
        assert url == "https://www.douyin.com/video/1234567890"

    def test_extract_short_url(self):
        """提取短链接"""
        text = "7.89 abc@def.com https://v.douyin.com/aBc123/ 复制此链接"
        url = extract_url_from_share_text(text)
        assert url == "https://v.douyin.com/aBc123/"

    def test_extract_http_no_scheme(self):
        """提取无协议的 URL"""
        text = "www.douyin.com/video/1234567890"
        url = extract_url_from_share_text(text)
        assert url == "http://www.douyin.com/video/1234567890"

    def test_no_url_found(self):
        """没有找到 URL"""
        text = "这只是一段普通文本"
        url = extract_url_from_share_text(text)
        assert url is None

    def test_reject_non_http_scheme(self):
        """拒绝非 HTTP(S) 协议"""
        with pytest.raises(ValueError, match="仅支持 http/https"):
            extract_url_from_share_text("file:///etc/passwd")

        with pytest.raises(ValueError, match="仅支持 http/https"):
            extract_url_from_share_text("ftp://example.com/file")


class TestURLNormalization:
    """URL 规范化测试"""

    def test_normalize_douyin_video_url(self):
        """规范化抖音视频 URL"""
        result = normalize_douyin_url("https://www.douyin.com/video/7123456789012345678")
        assert result["video_id"] == "7123456789012345678"
        assert result["platform"] == "douyin"
        assert result["normalized_url"] == "https://www.douyin.com/video/7123456789012345678"

    def test_normalize_short_url(self):
        """规范化短链接（需要展开）"""
        # 短链接需要先展开才能规范化
        result = normalize_douyin_url("https://v.douyin.com/aBc123/")
        assert result["platform"] == "douyin"
        assert result["requires_expansion"] is True

    def test_normalize_with_query_params(self):
        """带查询参数的 URL"""
        url = "https://www.douyin.com/video/7123456789012345678?utm_source=copy"
        result = normalize_douyin_url(url)
        assert result["video_id"] == "7123456789012345678"

    def test_invalid_douyin_url(self):
        """无效的抖音 URL"""
        with pytest.raises(ValueError, match="无法识别的抖音 URL"):
            normalize_douyin_url("https://www.douyin.com/invalid")


class TestSSRFProtection:
    """SSRF 防护测试"""

    def test_allow_public_ip(self):
        """允许公网 IP"""
        validate_url_safety("http://8.8.8.8/test")  # 不应抛出异常

    def test_block_localhost(self):
        """阻断 localhost"""
        with pytest.raises(SSRFError, match="禁止访问本地地址"):
            validate_url_safety("http://localhost/test")

        with pytest.raises(SSRFError, match="禁止访问本地地址"):
            validate_url_safety("http://127.0.0.1/test")

        with pytest.raises(SSRFError, match="禁止访问本地地址"):
            validate_url_safety("http://127.0.0.100/test")

    def test_block_private_network_rfc1918(self):
        """阻断 RFC1918 私有网络"""
        with pytest.raises(SSRFError, match="禁止访问私有网络"):
            validate_url_safety("http://10.0.0.1/test")

        with pytest.raises(SSRFError, match="禁止访问私有网络"):
            validate_url_safety("http://172.16.0.1/test")

        with pytest.raises(SSRFError, match="禁止访问私有网络"):
            validate_url_safety("http://192.168.1.1/test")

    def test_block_link_local(self):
        """阻断链路本地地址"""
        with pytest.raises(SSRFError, match="禁止访问链路本地地址"):
            validate_url_safety("http://169.254.1.1/test")

    def test_block_ipv6_localhost(self):
        """阻断 IPv6 localhost"""
        with pytest.raises(SSRFError, match="禁止访问本地地址"):
            validate_url_safety("http://[::1]/test")

        with pytest.raises(SSRFError, match="禁止访问本地地址"):
            validate_url_safety("http://[0:0:0:0:0:0:0:1]/test")

    def test_block_ipv6_link_local(self):
        """阻断 IPv6 链路本地"""
        with pytest.raises(SSRFError, match="禁止访问链路本地地址"):
            validate_url_safety("http://[fe80::1]/test")

    def test_block_cloud_metadata(self):
        """阻断云元数据地址"""
        with pytest.raises(SSRFError, match="禁止访问云元数据"):
            validate_url_safety("http://169.254.169.254/latest/meta-data")

    def test_redirect_chain_validation(self):
        """重定向链验证 - 每次重定向后的 URL 也需要检查"""
        # 这个测试需要模拟重定向
        # 真实场景：http://example.com -> http://127.0.0.1
        pass  # 在集成测试中实现

    def test_max_redirect_limit(self):
        """重定向次数限制"""
        # 这个在实际 HTTP 请求中测试
        pass


class TestURLExtractionEdgeCases:
    """边界情况测试"""

    def test_multiple_urls_return_first(self):
        """多个 URL 时返回第一个"""
        text = "看这个 https://www.douyin.com/video/111 和 https://www.douyin.com/video/222"
        url = extract_url_from_share_text(text)
        assert url == "https://www.douyin.com/video/111"

    def test_url_with_unicode(self):
        """包含 Unicode 字符的文本"""
        text = "看看这个🎬 https://www.douyin.com/video/123 很棒👍"
        url = extract_url_from_share_text(text)
        assert url == "https://www.douyin.com/video/123"

    def test_url_with_trailing_punctuation(self):
        """URL 后跟标点符号"""
        text = "https://www.douyin.com/video/123。"
        url = extract_url_from_share_text(text)
        assert url == "https://www.douyin.com/video/123"

    def test_empty_string(self):
        """空字符串"""
        url = extract_url_from_share_text("")
        assert url is None

    def test_whitespace_only(self):
        """仅空白字符"""
        url = extract_url_from_share_text("   \n\t  ")
        assert url is None
