"""
声音样本验证测试。

验证 VoiceValidator 的质检能力：
- 时长边界（10-30s）
- 削波失真检测
- 静音检测
- 噪音检测
- 多人声检测
- 错误格式处理
"""

import pytest
from pathlib import Path

# 检查 librosa 是否可用
try:
    import librosa  # noqa: F401
    import numpy as np
    LIBROSA_AVAILABLE = True
except ImportError:
    LIBROSA_AVAILABLE = False
    np = None

# 条件导入
if LIBROSA_AVAILABLE:
    from worker.capabilities.tts.voice_validator import VoiceValidator
    from worker.capabilities.tts.schemas import AudioQuality

pytestmark = pytest.mark.skipif(
    not LIBROSA_AVAILABLE,
    reason="librosa 未安装，需要 pip install librosa"
)


@pytest.fixture
def validator():
    """创建 VoiceValidator 实例。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")
    return VoiceValidator()


@pytest.fixture
def temp_audio_dir(tmp_path):
    """创建临时音频目录。"""
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    return audio_dir


def create_test_audio(
    output_path: Path,
    duration: float,
    sample_rate: int = 16000,
    add_clipping: bool = False,
    add_silence: bool = False,
    add_noise: bool = False,
):
    """
    创建测试音频文件。

    Args:
        output_path: 输出路径
        duration: 时长（秒）
        sample_rate: 采样率
        add_clipping: 是否添加削波
        add_silence: 是否添加长静音
        add_noise: 是否添加噪音
    """
    import soundfile as sf

    num_samples = int(duration * sample_rate)

    # 生成基础正弦波（模拟语音）
    t = np.linspace(0, duration, num_samples)
    audio = 0.3 * np.sin(2 * np.pi * 200 * t)  # 200Hz 正弦波

    if add_clipping:
        # 添加削波（振幅超过阈值）
        audio = np.clip(audio * 4, -0.99, 0.99)

    if add_silence:
        # 在中间添加 3 秒静音
        silence_start = num_samples // 2
        silence_end = silence_start + int(3 * sample_rate)
        audio[silence_start:silence_end] = 0

    if add_noise:
        # 添加白噪音（使用固定种子保证确定性）
        rng = np.random.RandomState(42)
        noise = rng.normal(0, 0.2, num_samples)
        audio = audio + noise

    sf.write(output_path, audio, sample_rate)


def test_valid_audio_pass(validator, temp_audio_dir):
    """测试合格音频通过验证。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "valid.wav"
    create_test_audio(audio_path, duration=15.0, sample_rate=22050)

    result = validator.validate(audio_path)

    assert result.valid is True
    assert result.quality in {AudioQuality.EXCELLENT, AudioQuality.GOOD}
    assert 14.0 < result.duration < 16.0
    assert result.sample_rate == 22050


def test_too_short_audio_rejected(validator, temp_audio_dir):
    """测试过短音频被拒绝。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "too_short.wav"
    create_test_audio(audio_path, duration=5.0)

    result = validator.validate(audio_path)

    assert result.valid is False
    assert result.quality == AudioQuality.REJECTED
    assert "过短" in result.error_message
    assert any("10 秒" in s for s in result.suggestions)


def test_too_long_audio_rejected(validator, temp_audio_dir):
    """测试过长音频被拒绝。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "too_long.wav"
    create_test_audio(audio_path, duration=35.0)

    result = validator.validate(audio_path)

    assert result.valid is False
    assert result.quality == AudioQuality.REJECTED
    assert "过长" in result.error_message
    assert any("30 秒" in s for s in result.suggestions)


def test_duration_boundary_10s(validator, temp_audio_dir):
    """测试 10 秒边界（最短合法时长）。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "boundary_10s.wav"
    create_test_audio(audio_path, duration=10.0)

    result = validator.validate(audio_path)

    assert result.valid is True
    assert 9.5 < result.duration < 10.5


def test_duration_boundary_30s(validator, temp_audio_dir):
    """测试 30 秒边界（最长合法时长）。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "boundary_30s.wav"
    create_test_audio(audio_path, duration=30.0)

    result = validator.validate(audio_path)

    assert result.valid is True
    assert 29.5 < result.duration < 30.5


def test_clipping_detection(validator, temp_audio_dir):
    """测试削波检测。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "clipped.wav"
    create_test_audio(audio_path, duration=15.0, add_clipping=True)

    result = validator.validate(audio_path)

    assert result.has_clipping is True
    assert result.valid is False
    assert result.quality == AudioQuality.POOR
    assert any("削波" in s for s in result.suggestions)


def test_silence_detection(validator, temp_audio_dir):
    """测试静音检测。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "with_silence.wav"
    create_test_audio(audio_path, duration=15.0, add_silence=True)

    result = validator.validate(audio_path)

    assert result.has_silence is True
    assert result.valid is False
    assert result.quality == AudioQuality.POOR
    assert any("静音" in s for s in result.suggestions)


def test_noise_detection(validator, temp_audio_dir):
    """测试噪音检测。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "noisy.wav"
    create_test_audio(audio_path, duration=15.0, add_noise=True)

    result = validator.validate(audio_path)

    # 噪音音频仍然可用，但质量降级
    assert result.has_noise is True
    assert result.quality in {AudioQuality.GOOD, AudioQuality.POOR}
    assert result.snr_db is not None
    assert result.snr_db < 15.0  # 低于阈值


def test_invalid_file_format(validator, temp_audio_dir):
    """测试无效文件格式。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "invalid.txt"
    audio_path.write_text("not an audio file")

    result = validator.validate(audio_path)

    assert result.valid is False
    assert result.quality == AudioQuality.REJECTED
    assert "无法读取" in result.error_message
    assert any("格式" in s for s in result.suggestions)


def test_nonexistent_file(validator, temp_audio_dir):
    """测试不存在的文件。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "nonexistent.wav"

    result = validator.validate(audio_path)

    assert result.valid is False
    assert result.quality == AudioQuality.REJECTED


def test_low_sample_rate_warning(validator, temp_audio_dir):
    """测试低采样率警告（仍然通过）。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "low_sr.wav"
    create_test_audio(audio_path, duration=15.0, sample_rate=8000)

    result = validator.validate(audio_path)

    # 低采样率仍然可用
    assert result.valid is True
    assert result.sample_rate == 8000
    assert any("采样率" in s for s in result.suggestions)


def test_stereo_audio_converted_to_mono(validator, temp_audio_dir):
    """测试立体声音频转为单声道处理。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    import soundfile as sf

    audio_path = temp_audio_dir / "stereo.wav"

    # 生成立体声音频（2 个声道）
    duration = 15.0
    sample_rate = 16000
    num_samples = int(duration * sample_rate)
    left_channel = 0.3 * np.sin(2 * np.pi * 200 * np.linspace(0, duration, num_samples))
    right_channel = 0.3 * np.sin(2 * np.pi * 250 * np.linspace(0, duration, num_samples))
    stereo_audio = np.stack([left_channel, right_channel], axis=1)

    sf.write(audio_path, stereo_audio, sample_rate)

    result = validator.validate(audio_path)

    assert result.channels == 2
    assert result.valid is True


def test_validation_result_has_required_fields(validator, temp_audio_dir):
    """测试验证结果包含所有必需字段。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "test.wav"
    create_test_audio(audio_path, duration=15.0)

    result = validator.validate(audio_path)

    # 检查所有字段存在
    assert hasattr(result, "valid")
    assert hasattr(result, "quality")
    assert hasattr(result, "duration")
    assert hasattr(result, "sample_rate")
    assert hasattr(result, "channels")
    assert hasattr(result, "has_clipping")
    assert hasattr(result, "has_noise")
    assert hasattr(result, "has_silence")
    assert hasattr(result, "has_multiple_speakers")
    assert hasattr(result, "snr_db")
    assert hasattr(result, "error_message")
    assert hasattr(result, "suggestions")


def test_quality_excellent_for_clean_audio(validator, temp_audio_dir):
    """测试清晰音频获得 EXCELLENT 评级。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    audio_path = temp_audio_dir / "clean.wav"
    create_test_audio(audio_path, duration=15.0, sample_rate=22050)

    result = validator.validate(audio_path)

    assert result.quality == AudioQuality.EXCELLENT
    assert result.valid is True
    assert not result.has_clipping
    assert not result.has_silence
    assert result.has_noise is False  # 清晰音频不应被标记为有噪音


def test_speech_like_harmonic_clean_vs_noisy(validator, temp_audio_dir):
    """测试语音类谐波信号：纯净版不应标记为噪音，加噪版应标记为噪音。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    import soundfile as sf

    # 参数
    sample_rate = 16000
    duration = 15.0
    num_samples = int(duration * sample_rate)

    # 生成语音类谐波混合信号
    t = np.linspace(0, duration, num_samples)
    audio_clean = sum(
        amplitude * np.sin(2 * np.pi * frequency * t)
        for frequency, amplitude in [
            (220, 0.14),
            (440, 0.10),
            (880, 0.08),
            (1760, 0.06),
            (2640, 0.04),
        ]
    )

    # 纯净版
    clean_path = temp_audio_dir / "harmonic_clean.wav"
    sf.write(clean_path, audio_clean, sample_rate)

    # 加噪版（使用固定种子保证确定性）
    rng = np.random.RandomState(42)
    noise = rng.normal(0, 0.12, num_samples)
    audio_noisy = audio_clean + noise

    noisy_path = temp_audio_dir / "harmonic_noisy.wav"
    sf.write(noisy_path, audio_noisy, sample_rate)

    # 验证纯净版
    result_clean = validator.validate(clean_path)
    assert result_clean.has_noise is False, (
        f"纯净谐波信号不应被标记为噪音 (SNR={result_clean.snr_db:.2f}dB)"
    )
    assert result_clean.snr_db >= validator.MIN_SNR_DB, (
        f"纯净谐波信号 SNR 应 >= {validator.MIN_SNR_DB}dB，实际 {result_clean.snr_db:.2f}dB"
    )

    # 验证加噪版
    result_noisy = validator.validate(noisy_path)
    assert result_noisy.has_noise is True, (
        f"加噪谐波信号应被标记为噪音 (SNR={result_noisy.snr_db:.2f}dB)"
    )
    assert result_noisy.snr_db < validator.MIN_SNR_DB, (
        f"加噪谐波信号 SNR 应 < {validator.MIN_SNR_DB}dB，实际 {result_noisy.snr_db:.2f}dB"
    )
