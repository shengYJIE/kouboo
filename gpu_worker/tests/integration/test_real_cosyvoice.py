"""
CosyVoice 真实模型集成测试。

要求：
- GPU 硬件
- 真实 CosyVoice 模型权重
- 真实参考音频和文本

环境变量：
- COSYVOICE_MODEL_PATH: CosyVoice 模型路径
- KOUBOO_REAL_VOICE_AUDIO: 参考音频文件路径
- KOUBOO_REAL_VOICE_TEXT: 参考音频对应的文本
- KOUBOO_REAL_TTS_TEXT: 要合成的文本
"""

import os
import wave
from pathlib import Path

import pytest


@pytest.mark.real_model
def test_real_cosyvoice_synthesis(tmp_path):
    """
    真实 CosyVoice 模型合成测试（smoke test）。

    需要四个环境变量：
    - COSYVOICE_MODEL_PATH
    - KOUBOO_REAL_VOICE_AUDIO
    - KOUBOO_REAL_VOICE_TEXT
    - KOUBOO_REAL_TTS_TEXT
    """
    required_vars = [
        "COSYVOICE_MODEL_PATH",
        "KOUBOO_REAL_VOICE_AUDIO",
        "KOUBOO_REAL_VOICE_TEXT",
        "KOUBOO_REAL_TTS_TEXT",
    ]

    missing_vars = [var for var in required_vars if not os.environ.get(var)]

    if missing_vars:
        pytest.skip(
            f"Missing required environment variables: {', '.join(missing_vars)}. "
            f"Set all of: {', '.join(required_vars)}"
        )

    model_path = Path(os.environ["COSYVOICE_MODEL_PATH"])
    reference_audio_path = Path(os.environ["KOUBOO_REAL_VOICE_AUDIO"])
    reference_text = os.environ["KOUBOO_REAL_VOICE_TEXT"]
    tts_text = os.environ["KOUBOO_REAL_TTS_TEXT"]

    assert model_path.exists(), f"Model path does not exist: {model_path}"
    assert reference_audio_path.exists(), f"Reference audio does not exist: {reference_audio_path}"

    with wave.open(str(reference_audio_path), 'rb') as wav_file:
        reference_sample_rate = wav_file.getframerate()
        reference_channels = wav_file.getnchannels()
        reference_frames = wav_file.getnframes()

    assert reference_sample_rate > 0, "Reference audio sample rate must be positive"
    assert reference_channels == 1, "Reference audio must be mono"
    assert reference_frames > 0, "Reference audio must have frames"

    from worker.capabilities.tts.cosyvoice_adapter import CosyVoiceAdapter
    from worker.capabilities.tts.schemas import SynthesisRequest, VoiceProfile

    voice_profile = VoiceProfile(
        voice_id="real_test_voice",
        reference_audio=reference_audio_path,
        reference_text=reference_text,
        sample_rate=reference_sample_rate,
        language="zh-CN",
    )

    adapter = CosyVoiceAdapter(
        model_name=str(model_path),
        cache_dir=tmp_path / "cosyvoice_cache",
    )

    request = SynthesisRequest(
        text=tts_text,
        voice_profile=voice_profile,
        emotion="neutral",
        speed=1.0,
    )

    result = adapter.synthesize(request)

    assert result.audio_path.exists(), "Output audio file must exist"
    assert result.audio_path.stat().st_size > 0, "Output audio file must be non-empty"
    assert result.from_cache is False, "First synthesis should not be from cache"
    assert result.sample_rate > 0, "Sample rate must be positive"
    assert result.duration > 0, "Duration must be positive"

    with wave.open(str(result.audio_path), 'rb') as wav_file:
        output_channels = wav_file.getnchannels()
        output_sample_rate = wav_file.getframerate()
        output_frames = wav_file.getnframes()

    assert output_channels == 1, "Output must be mono"
    assert output_sample_rate == result.sample_rate, "Output sample rate must match result.sample_rate"
    assert output_frames > 0, "Output must have frames"

    actual_duration = output_frames / output_sample_rate
    assert actual_duration > 0, "Actual duration must be positive"

    assert abs(actual_duration - result.duration) < 0.1, (
        f"Result duration {result.duration}s should match actual {actual_duration}s"
    )
