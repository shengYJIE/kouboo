"""
文案改写和情绪标签的数据结构定义。
"""

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional


class Emotion(str, Enum):
    """
    受控情绪枚举（对应 CosyVoice 支持的情绪）。

    用户 override 始终优先于 AI 推断。
    """
    NEUTRAL = "neutral"          # 平静、中性
    HAPPY = "happy"              # 开心、愉悦
    SAD = "sad"                  # 悲伤、沮丧
    ANGRY = "angry"              # 生气、愤怒
    FEARFUL = "fearful"          # 恐惧、害怕
    SURPRISED = "surprised"      # 惊讶、意外
    DISGUSTED = "disgusted"      # 厌恶、反感


@dataclass
class SentenceVersion:
    """
    单句的一个改写版本。

    Attributes:
        version: 版本号（0 = 原文，1+ = 改写版本）
        text: 文本内容
        emotion: 推断或指定的情绪
        created_at: 创建时间戳（ISO 8601）
    """
    version: int
    text: str
    emotion: Emotion
    created_at: str


@dataclass
class Sentence:
    """
    带版本历史的句子。

    Attributes:
        id: 句子 ID（对应转写 segment ID）
        versions: 所有版本（至少包含 version=0 原文）
        active_version: 当前激活的版本号
        user_emotion_override: 用户手动指定的情绪（优先级最高）
    """
    id: str
    versions: List[SentenceVersion]
    active_version: int
    user_emotion_override: Optional[Emotion] = None

    @property
    def current_text(self) -> str:
        """获取当前激活版本的文本。"""
        return self.versions[self.active_version].text

    @property
    def current_emotion(self) -> Emotion:
        """获取当前有效情绪（用户 override > 版本情绪）。"""
        return self.user_emotion_override or self.versions[self.active_version].emotion


@dataclass
class RewriteRequest:
    """
    改写请求。

    Attributes:
        sentences: 要改写的句子列表（可以是整篇或单句）
        style_prompt: 风格提示（如"更口语化""更正式"）
        preserve_emotion: 是否保留原情绪（否则重新推断）
    """
    sentences: List[str]
    style_prompt: Optional[str] = None
    preserve_emotion: bool = False


@dataclass
class RewriteResult:
    """
    改写结果。

    Attributes:
        rewritten_sentences: 改写后的句子列表
        emotions: 每句推断的情绪（与 rewritten_sentences 一一对应）
        confidence: 整体置信度（0-1）
    """
    rewritten_sentences: List[str]
    emotions: List[Emotion]
    confidence: float

    def __post_init__(self):
        """验证结果一致性。"""
        if len(self.rewritten_sentences) != len(self.emotions):
            raise ValueError(
                f"句子数量 ({len(self.rewritten_sentences)}) "
                f"与情绪数量 ({len(self.emotions)}) 不匹配"
            )
        if not 0 <= self.confidence <= 1:
            raise ValueError(f"置信度必须在 [0, 1] 范围内，当前值: {self.confidence}")


@dataclass
class MarketingGenerationRequest:
    """Structured brief for one new marketing script."""

    template: str
    max_length: int
    product_name: str
    selling_points: Optional[str] = None
    target_audience: Optional[str] = None
    promotion: Optional[str] = None
    persona_style: Optional[str] = None

    def __post_init__(self):
        if not self.product_name.strip():
            raise ValueError("product_name must not be empty")
        if not 50 <= self.max_length <= 2000:
            raise ValueError("max_length must be between 50 and 2000")


@dataclass
class MarketingGenerationResult:
    """Validated whole-script response from Qwen."""

    generated_text: str
    confidence: float

    def __post_init__(self):
        if not self.generated_text.strip():
            raise ValueError("generated_text must not be empty")
        if not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")


@dataclass
class EmotionTagRequest:
    """
    情绪标注请求（不改写文本，只推断情绪）。

    Attributes:
        sentences: 要标注情绪的句子列表
    """
    sentences: List[str]


@dataclass
class EmotionTagResult:
    """
    情绪标注结果。

    Attributes:
        emotions: 每句推断的情绪（与输入句子一一对应）
        confidence: 整体置信度（0-1）
    """
    emotions: List[Emotion]
    confidence: float

    def __post_init__(self):
        """验证结果一致性。"""
        if not 0 <= self.confidence <= 1:
            raise ValueError(f"置信度必须在 [0, 1] 范围内，当前值: {self.confidence}")
