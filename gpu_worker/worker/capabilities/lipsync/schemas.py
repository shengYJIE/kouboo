"""
LstmSync 唇形同步的数据结构定义。
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, List


@dataclass
class LipsyncRequest:
    """唇形同步请求"""
    audio_path: Path
    video_path: Path

    # 可选参数
    pads: List[int] = field(default_factory=lambda: [0, 10, 0, 0])
    face_det_batch_size: int = 16
    wav2lip_batch_size: int = 128

    # 缓存
    sentence_id: Optional[str] = None
    audio_version: Optional[int] = None

    def cache_key(self) -> str:
        """生成缓存键"""
        import hashlib

        # 缓存键基于音频和视频路径
        audio_stat = self.audio_path.stat()
        video_stat = self.video_path.stat()

        key_parts = [
            str(self.audio_path),
            str(audio_stat.st_mtime),
            str(audio_stat.st_size),
            str(self.video_path),
            str(video_stat.st_mtime),
            str(video_stat.st_size),
            str(self.pads),
            str(self.audio_version or 0),
        ]
        key_string = "|".join(key_parts)
        return hashlib.sha256(key_string.encode()).hexdigest()


@dataclass
class LipsyncResult:
    """唇形同步结果"""
    success: bool
    output_path: Path

    # 性能信息
    duration: float  # 处理时长（秒）

    # 缓存信息
    from_cache: bool = False
    cache_key: Optional[str] = None

    # 错误信息
    error_message: Optional[str] = None


@dataclass
class LipsyncQuality:
    """唇形同步质量评估"""
    sync_score: float  # 同步分数 (0-1)
    confidence: float  # 置信度 (0-1)
    frame_scores: List[float]  # 每帧的同步分数

    # 质量指标
    avg_score: float
    min_score: float
    max_score: float
    std_score: float

    @classmethod
    def from_frame_scores(cls, frame_scores: List[float]) -> "LipsyncQuality":
        """从帧分数计算质量指标"""
        import statistics

        if not frame_scores:
            return cls(
                sync_score=0.0,
                confidence=0.0,
                frame_scores=[],
                avg_score=0.0,
                min_score=0.0,
                max_score=0.0,
                std_score=0.0,
            )

        avg_score = statistics.mean(frame_scores)
        min_score = min(frame_scores)
        max_score = max(frame_scores)
        std_score = statistics.stdev(frame_scores) if len(frame_scores) > 1 else 0.0

        # 综合评分：平均分 - 标准差（惩罚不稳定）
        sync_score = max(0.0, avg_score - std_score * 0.5)

        # 置信度：基于最小分数和稳定性
        confidence = min_score * (1.0 - std_score)

        return cls(
            sync_score=sync_score,
            confidence=confidence,
            frame_scores=frame_scores,
            avg_score=avg_score,
            min_score=min_score,
            max_score=max_score,
            std_score=std_score,
        )
