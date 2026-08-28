"""
TTS（文本转语音）能力模块。
"""

from .schemas import (
    AudioQuality,
    SynthesisRequest,
    SynthesisResult,
    VoiceProfile,
    VoiceValidationResult,
)
from .voice_validator import VoiceValidator
from .cosyvoice_adapter import CosyVoiceAdapter

__all__ = [
    "AudioQuality",
    "CosyVoiceAdapter",
    "SynthesisRequest",
    "SynthesisResult",
    "VoiceProfile",
    "VoiceValidationResult",
    "VoiceValidator",
]
