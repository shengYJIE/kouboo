"""
TTS 数据结构定义。
"""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


class AudioQuality(str, Enum):
    """
    音频质量评估结果。
    """
    EXCELLENT = "excellent"  # 优秀：清晰、无噪音、无削波
    GOOD = "good"            # 良好：轻微噪音或失真，可用
    POOR = "poor"            # 较差：明显噪音、削波或多人声
    REJECTED = "rejected"    # 拒绝：时长不符、静音过多或无法使用


@dataclass
class VoiceValidationResult:
    """
    声音样本验证结果。

    Attributes:
        valid: 是否通过验证
        quality: 质量评估（EXCELLENT/GOOD/POOR/REJECTED）
        duration: 音频时长（秒）
        sample_rate: 采样率（Hz）
        channels: 声道数
        has_clipping: 是否有削波失真
        has_noise: 是否有背景噪音
        has_silence: 是否有过长静音（>2s）
        has_multiple_speakers: 是否有多人声
        snr_db: 信噪比（dB），None 表示无法计算
        error_message: 错误信息（验证失败时）
        suggestions: 改进建议列表
    """
    valid: bool
    quality: AudioQuality
    duration: float
    sample_rate: int
    channels: int
    has_clipping: bool
    has_noise: bool
    has_silence: bool
    has_multiple_speakers: bool
    snr_db: Optional[float] = None
    error_message: Optional[str] = None
    suggestions: list[str] = field(default_factory=list)

@dataclass
class VoiceProfile:
    """
    声音配置文件（用于 CosyVoice 克隆）。

    Attributes:
        voice_id: 声音 ID（对应资源库中的声音样本）
        reference_audio: 参考音频路径
        reference_text: 参考音频对应的文本内容
        sample_rate: 采样率
        language: 语言代码（zh-CN, en-US 等）
    """
    voice_id: str
    reference_audio: Path
    reference_text: str
    sample_rate: int
    language: str = "zh-CN"


@dataclass
class SynthesisRequest:
    """
    语音合成请求。

    Attributes:
        text: 要合成的文本
        voice_profile: 声音配置
        emotion: 情绪标签（neutral/happy/sad/angry 等）
        speed: 语速（0.5-2.0，默认 1.0）
        sentence_id: 句子 ID（用于缓存）
        text_version: 文本版本号（用于缓存失效）
    """
    text: str
    voice_profile: VoiceProfile
    emotion: str = "neutral"
    speed: float = 1.0
    sentence_id: Optional[str] = None
    text_version: Optional[int] = None
    cache_namespace: str = "cosyvoice3-2512-transformers-4.51.3-tokenizers-0.21.4"

    def __post_init__(self):
        """验证参数。"""
        if not self.text.strip():
            raise ValueError("文本不能为空")
        if not 0.5 <= self.speed <= 2.0:
            raise ValueError(f"语速必须在 [0.5, 2.0] 范围内，当前值: {self.speed}")

    def cache_key(self) -> str:
        """
        生成缓存键。

        相同句子/声音/情绪/速度/版本 → 相同缓存键 → 复用音频。

        Returns:
            缓存键字符串
        """
        import hashlib

        # 组合所有影响合成结果的因素
        reference_hash = hashlib.sha256(
            self.voice_profile.reference_audio.read_bytes()
        ).hexdigest()
        key_parts = [
            self.text,
            self.voice_profile.voice_id,
            self.voice_profile.reference_text,
            reference_hash,
            self.emotion,
            str(self.speed),
            str(self.text_version or 0),
            self.cache_namespace,
        ]
        key_string = "|".join(key_parts)

        # 生成 SHA-256 哈希
        return hashlib.sha256(key_string.encode()).hexdigest()


@dataclass
class SynthesisResult:
    """
    语音合成结果。

    Attributes:
        audio_path: 生成的音频文件路径
        duration: 音频时长（秒）
        sample_rate: 采样率（Hz）
        cache_key: 缓存键（用于复用检测）
        from_cache: 是否来自缓存
    """
    audio_path: Path
    duration: float
    sample_rate: int
    cache_key: str
    from_cache: bool = False

    def __post_init__(self):
        """验证结果。"""
        if self.duration <= 0:
            raise ValueError(f"音频时长必须 > 0，当前值: {self.duration}")
        if self.sample_rate <= 0:
            raise ValueError(f"采样率必须 > 0，当前值: {self.sample_rate}")
