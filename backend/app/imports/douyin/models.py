"""抖音导入数据模型"""
from dataclasses import dataclass
from typing import Optional


@dataclass
class ImportResult:
    """导入结果"""
    video_id: str
    title: str
    video_url: str
    cover_url: str
    description: Optional[str]
    author: Optional[str]
    duration: float  # 秒
    channel_used: str  # "primary" 或 "ytdlp"


class ImportError(Exception):
    """导入错误"""

    def __init__(self, code: str, message: str, retryable: bool = False):
        self.code = code
        self.message = message
        self.retryable = retryable
        super().__init__(f"{code}: {message}")


# 错误码常量
ERROR_CODES = {
    "INVALID_URL": "无效的 URL",
    "SSRF_BLOCKED": "URL 被安全策略阻止",
    "VIDEO_NOT_FOUND": "视频不存在或已被删除",
    "VIDEO_PRIVATE": "视频已设为私密，建议：直接上传视频文件",
    "GEO_RESTRICTED": "视频仅限特定地区访问",
    "TIMEOUT": "请求超时，请稍后重试",
    "PRIMARY_PARSE_FAILED": "主解析器失败",
    "YTDLP_FAILED": "yt-dlp 解析失败",
    "YTDLP_NOT_AVAILABLE": "yt-dlp 未安装",
    "ALL_CHANNELS_FAILED": "所有通道均失败",
}
