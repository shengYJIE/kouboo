"""
文案改写与情绪标签能力模块。
"""

from .schemas import (
    Emotion,
    EmotionTagRequest,
    EmotionTagResult,
    MarketingGenerationRequest,
    MarketingGenerationResult,
    RewriteRequest,
    RewriteResult,
    Sentence,
    SentenceVersion,
)
from .qwen_adapter import QwenAdapter

__all__ = [
    "Emotion",
    "EmotionTagRequest",
    "EmotionTagResult",
    "MarketingGenerationRequest",
    "MarketingGenerationResult",
    "QwenAdapter",
    "RewriteRequest",
    "RewriteResult",
    "Sentence",
    "SentenceVersion",
]
