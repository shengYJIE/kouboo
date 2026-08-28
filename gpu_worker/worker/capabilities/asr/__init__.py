"""ASR 能力模块"""

from .whisper_adapter import WhisperAdapter, TranscriptionResult, Segment, Word
from .segmenter import ChineseSegmenter

__all__ = [
    "WhisperAdapter",
    "TranscriptionResult",
    "Segment",
    "Word",
    "ChineseSegmenter",
]
