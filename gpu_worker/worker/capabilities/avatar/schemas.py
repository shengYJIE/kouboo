"""
人物视频质检和预处理的数据结构定义。
"""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional, List, Tuple


class FaceCount(str, Enum):
    """人脸数量枚举"""
    NONE = "none"  # 无人脸
    SINGLE = "single"  # 单人脸
    MULTIPLE = "multiple"  # 多人脸


class VideoQuality(str, Enum):
    """视频质量评级"""
    EXCELLENT = "excellent"  # 优秀：清晰、无遮挡、单人、帧率标准
    GOOD = "good"  # 良好：轻微问题但可用
    POOR = "poor"  # 较差：明显问题但可能修复
    REJECTED = "rejected"  # 拒绝：无法使用


class IssueType(str, Enum):
    """质检问题类型"""
    NO_FACE = "no_face"  # 无人脸
    MULTIPLE_FACES = "multiple_faces"  # 多人脸
    FACE_TOO_SMALL = "face_too_small"  # 人脸过小
    MOUTH_OCCLUDED = "mouth_occluded"  # 嘴部遮挡
    BLUR = "blur"  # 模糊
    LOW_RESOLUTION = "low_resolution"  # 分辨率过低
    INCONSISTENT_FRAMERATE = "inconsistent_framerate"  # 帧率不一致
    DECODE_FAILURE = "decode_failure"  # 解码失败
    TOO_SHORT = "too_short"  # 时长过短
    TOO_LONG = "too_long"  # 时长过长


@dataclass
class FaceDetectionResult:
    """人脸检测结果"""
    face_count: FaceCount
    bounding_boxes: List[Tuple[int, int, int, int]]  # [(x, y, w, h), ...]
    confidences: List[float]  # 每个人脸的置信度
    largest_face_ratio: Optional[float] = None  # 最大人脸占画面比例


@dataclass
class QualityIssue:
    """质量问题"""
    issue_type: IssueType
    severity: str  # "critical" | "warning" | "info"
    description: str
    suggestion: str


@dataclass
class VideoQualityResult:
    """视频质检结果"""
    valid: bool
    quality: VideoQuality

    # 基本信息
    duration: float  # 秒
    width: int
    height: int
    fps: float
    total_frames: int

    # 人脸检测
    face_detection: FaceDetectionResult

    # 质量指标
    is_blurry: bool
    blur_score: Optional[float] = None  # 拉普拉斯方差，越低越模糊
    has_audio: bool = False

    # 问题列表
    issues: List[QualityIssue] = field(default_factory=list)

    # 综合建议
    suggestions: List[str] = field(default_factory=list)

    def __post_init__(self):
        """后处理：根据问题自动填充建议"""
        if not self.suggestions:
            self.suggestions = [issue.suggestion for issue in self.issues if issue.severity == "critical"]


@dataclass
class PreprocessConfig:
    """预处理配置"""
    target_fps: float = 25.0  # 目标帧率
    remove_audio: bool = True  # 移除音轨
    detect_loop_boundary: bool = True  # 检测循环边界
    normalize_resolution: bool = False  # 标准化分辨率
    target_width: Optional[int] = None  # 目标宽度
    target_height: Optional[int] = None  # 目标高度


@dataclass
class PreprocessResult:
    """预处理结果"""
    success: bool
    output_path: Path

    # 处理信息
    original_fps: float
    target_fps: float
    fps_changed: bool

    audio_removed: bool
    resolution_changed: bool

    # 循环边界（如果检测）
    loop_start_frame: Optional[int] = None
    loop_end_frame: Optional[int] = None

    # 错误信息
    error_message: Optional[str] = None


@dataclass
class AvatarMetadata:
    """人物库元数据"""
    avatar_id: str
    name: str
    description: str

    # 原始视频
    original_video_path: Path

    # 预处理视频
    preprocessed_video_path: Optional[Path] = None
    preprocessed_version: Optional[str] = None  # 缓存版本标识

    # 质检结果
    quality_result: Optional[VideoQualityResult] = None

    # 创建时间
    created_at: str = ""
    updated_at: str = ""

    def cache_key(self) -> str:
        """生成预处理缓存键"""
        import hashlib

        # 缓存键基于原始视频路径和修改时间
        video_stat = self.original_video_path.stat()
        key_parts = [
            str(self.original_video_path),
            str(video_stat.st_mtime),
            str(video_stat.st_size),
        ]
        key_string = "|".join(key_parts)
        return hashlib.sha256(key_string.encode()).hexdigest()


@dataclass
class AvatarLibrary:
    """人物库"""
    avatars: List[AvatarMetadata] = field(default_factory=list)

    def add_avatar(self, avatar: AvatarMetadata) -> None:
        """添加人物"""
        # 检查是否已存在
        existing = self.get_avatar(avatar.avatar_id)
        if existing:
            # 更新现有人物
            self.avatars.remove(existing)
        self.avatars.append(avatar)

    def get_avatar(self, avatar_id: str) -> Optional[AvatarMetadata]:
        """获取人物"""
        for avatar in self.avatars:
            if avatar.avatar_id == avatar_id:
                return avatar
        return None

    def remove_avatar(self, avatar_id: str) -> bool:
        """移除人物"""
        avatar = self.get_avatar(avatar_id)
        if avatar:
            self.avatars.remove(avatar)
            return True
        return False

    def list_avatars(self, quality_filter: Optional[VideoQuality] = None) -> List[AvatarMetadata]:
        """列出人物"""
        if quality_filter is None:
            return self.avatars

        return [
            avatar for avatar in self.avatars
            if avatar.quality_result and avatar.quality_result.quality == quality_filter
        ]
