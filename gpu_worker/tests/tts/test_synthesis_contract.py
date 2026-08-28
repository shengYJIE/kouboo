"""
CosyVoice 合成合同测试。

验证 CosyVoiceAdapter 的合成能力：
- 按句生成
- 缓存策略（相同句子/声音/情绪复用）
- 输出格式（采样率、时长、无 NaN/削波）
- 错误处理
"""

import sys
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import torch

from worker.capabilities.tts.cosyvoice_adapter import CosyVoiceAdapter
from worker.capabilities.tts.schemas import (
    SynthesisRequest,
    SynthesisResult,
    VoiceProfile,
)

# 检查依赖是否可用
try:
    import librosa  # noqa: F401
    import numpy as np
    LIBROSA_AVAILABLE = True
except ImportError:
    LIBROSA_AVAILABLE = False
    np = None


def _make_wav_writer():
    """创建 stdlib wave 写入函数作为假 torchaudio.save。"""
    def save_wav(filepath, waveform, sample_rate):
        if waveform.dim() == 2:
            audio_data = waveform[0].numpy()
        else:
            audio_data = waveform.numpy()
        audio_int16 = (audio_data * 32767).astype('int16')
        with wave.open(str(filepath), 'wb') as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(sample_rate)
            wav_file.writeframes(audio_int16.tobytes())
    return save_wav


def test_synthesize_with_injected_model(tmp_path, monkeypatch):
    """测试使用注入模型进行合成，验证官方 API 调用契约，且在 torchaudio 不可用时仍能工作。"""
    monkeypatch.setitem(sys.modules, "torchaudio", None)

    fake_model = Mock()
    fake_model.sample_rate = 24000

    def fake_inference(*args, **kwargs):
        num_samples = 24000
        t = torch.linspace(0, 1, num_samples)
        audio_tensor = (0.3 * torch.sin(2 * torch.pi * 440 * t)).unsqueeze(0)
        yield {"tts_speech": audio_tensor}

    fake_model.inference_zero_shot = Mock(side_effect=fake_inference)

    ref_audio = tmp_path / "ref.wav"
    _make_wav_writer()(ref_audio, torch.randn(1, 24000), 24000)

    voice_profile = SimpleNamespace(
        voice_id="test_voice",
        reference_audio=ref_audio,
        reference_text="参考文本",
        sample_rate=24000,
    )

    adapter = CosyVoiceAdapter(
        model_name="fake",
        cache_dir=tmp_path / "cache",
        model=fake_model,
    )

    request = SynthesisRequest(
        text="测试文本",
        voice_profile=voice_profile,
    )

    result = adapter.synthesize(request)

    fake_model.inference_zero_shot.assert_called_once_with(
        request.text,
        f"You are a helpful assistant.<|endofprompt|>{voice_profile.reference_text}",
        str(voice_profile.reference_audio),
        stream=False,
        speed=request.speed,
    )
    assert result.audio_path.exists()
    assert result.from_cache is False
    assert result.sample_rate == 24000
    assert result.duration > 0
    with wave.open(str(result.audio_path), "rb") as wav_file:
        assert wav_file.getnchannels() == 1
        assert wav_file.getframerate() == 24000
        assert wav_file.getnframes() > 0


def test_short_zero_shot_output_falls_back_to_cross_lingual(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torchaudio", None)

    fake_model = Mock()
    fake_model.sample_rate = 24000

    def failing_zero_shot(*args, **kwargs):
        raise RuntimeError(
            "Calculated padded input size per channel: (3). "
            "Kernel size: (4). Kernel size can't be greater than actual input size"
        )
        yield

    def fake_cross_lingual(*args, **kwargs):
        yield {"tts_speech": torch.zeros(1, 24000)}

    fake_model.inference_zero_shot = Mock(side_effect=failing_zero_shot)
    fake_model.inference_cross_lingual = Mock(side_effect=fake_cross_lingual)

    ref_audio = tmp_path / "ref.wav"
    _make_wav_writer()(ref_audio, torch.randn(1, 24000), 24000)
    voice_profile = SimpleNamespace(
        voice_id="test_voice",
        reference_audio=ref_audio,
        reference_text="reference transcript",
        sample_rate=24000,
    )
    adapter = CosyVoiceAdapter(
        model_name="fake",
        cache_dir=tmp_path / "cache",
        model=fake_model,
    )
    request = SynthesisRequest(text="short target", voice_profile=voice_profile)

    result = adapter.synthesize(request)

    assert result.audio_path.exists()
    fake_model.inference_cross_lingual.assert_called_once_with(
        "You are a helpful assistant.<|endofprompt|>short target",
        str(ref_audio),
        stream=False,
        speed=request.speed,
    )


def test_latin_dominant_text_uses_cross_lingual_synthesis(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torchaudio", None)

    fake_model = Mock()
    fake_model.sample_rate = 24000

    def fake_inference(*args, **kwargs):
        yield {"tts_speech": torch.zeros(1, 24000)}

    fake_model.inference_zero_shot = Mock(side_effect=fake_inference)
    fake_model.inference_cross_lingual = Mock(side_effect=fake_inference)
    ref_audio = tmp_path / "ref.wav"
    _make_wav_writer()(ref_audio, torch.randn(1, 24000), 24000)
    voice_profile = SimpleNamespace(
        voice_id="test_voice",
        reference_audio=ref_audio,
        reference_text="大家好，我是你们的老朋友。",
        sample_rate=24000,
    )
    adapter = CosyVoiceAdapter(
        model_name="fake",
        cache_dir=tmp_path / "cache",
        model=fake_model,
    )
    request = SynthesisRequest(
        text="Rei viene trends了。",
        voice_profile=voice_profile,
    )

    result = adapter.synthesize(request)

    assert result.audio_path.exists()
    fake_model.inference_zero_shot.assert_not_called()
    fake_model.inference_cross_lingual.assert_called_once_with(
        "You are a helpful assistant.<|endofprompt|>Rei viene trends了。",
        str(ref_audio),
        stream=False,
        speed=request.speed,
    )


def test_official_loader_contract(tmp_path, monkeypatch):
    """测试官方 CosyVoice3 AutoModel 加载器契约。"""
    model_path = tmp_path / "FunAudioLLM" / "Fun-CosyVoice3-0.5B-2512"
    model_path.mkdir(parents=True)

    fake_model_instance = Mock()
    fake_model_instance.sample_rate = 24000
    fake_automodel_func = Mock(return_value=fake_model_instance)

    # Install complete module hierarchy for: from cosyvoice.cli.cosyvoice import AutoModel
    fake_cli_cosyvoice_module = SimpleNamespace(AutoModel=fake_automodel_func)
    fake_cli_module = SimpleNamespace(cosyvoice=fake_cli_cosyvoice_module)
    fake_cosyvoice_module = SimpleNamespace(cli=fake_cli_module)

    monkeypatch.setitem(sys.modules, "cosyvoice", fake_cosyvoice_module)
    monkeypatch.setitem(sys.modules, "cosyvoice.cli", fake_cli_module)
    monkeypatch.setitem(sys.modules, "cosyvoice.cli.cosyvoice", fake_cli_cosyvoice_module)

    CosyVoiceAdapter(
        model_name=str(model_path),
        cache_dir=tmp_path / "cache",
    )

    # Assert exact call with no load_jit or load_vllm
    fake_automodel_func.assert_called_once_with(
        model_dir=str(model_path),
        load_trt=False,
        fp16=True
    )


def test_cache_isolation_by_voice_id(tmp_path, monkeypatch):
    """测试缓存按 voice_id 隔离：清除一个声音的缓存不影响其他声音。"""
    monkeypatch.setitem(sys.modules, "torchaudio", SimpleNamespace(save=_make_wav_writer()))

    fake_model = Mock()
    fake_model.sample_rate = 24000

    def fake_inference(*args, **kwargs):
        num_samples = 24000
        t = torch.linspace(0, 1, num_samples)
        audio_tensor = (0.3 * torch.sin(2 * torch.pi * 440 * t)).unsqueeze(0)
        yield {"tts_speech": audio_tensor}

    fake_model.inference_zero_shot = fake_inference

    ref_audio1 = tmp_path / "voice1.wav"
    ref_audio2 = tmp_path / "voice2.wav"
    _make_wav_writer()(ref_audio1, torch.randn(1, 24000), 24000)
    _make_wav_writer()(ref_audio2, torch.randn(1, 24000), 24000)

    voice1 = SimpleNamespace(
        voice_id="voice_001",
        reference_audio=ref_audio1,
        reference_text="参考文本1",
        sample_rate=24000,
    )

    voice2 = SimpleNamespace(
        voice_id="voice_002",
        reference_audio=ref_audio2,
        reference_text="参考文本2",
        sample_rate=24000,
    )

    adapter = CosyVoiceAdapter(
        model_name="fake",
        cache_dir=tmp_path / "cache",
        model=fake_model,
    )

    request1 = SynthesisRequest(text="测试文本", voice_profile=voice1)
    request2 = SynthesisRequest(text="测试文本", voice_profile=voice2)

    result1 = adapter.synthesize(request1)
    result2 = adapter.synthesize(request2)

    assert result1.audio_path.exists()
    assert result2.audio_path.exists()

    adapter.clear_cache(voice_id="voice_001")

    assert not result1.audio_path.exists()
    assert result2.audio_path.exists()


def test_compact_voice_directory_in_cache_path(tmp_path, monkeypatch):
    """测试缓存路径使用 16 字符 SHA-256 派生的 voice 目录，避免 Windows 路径过长。"""
    monkeypatch.setitem(sys.modules, "torchaudio", SimpleNamespace(save=_make_wav_writer()))

    fake_model = Mock()
    fake_model.sample_rate = 24000

    def fake_inference(*args, **kwargs):
        num_samples = 24000
        t = torch.linspace(0, 1, num_samples)
        audio_tensor = (0.3 * torch.sin(2 * torch.pi * 440 * t)).unsqueeze(0)
        yield {"tts_speech": audio_tensor}

    fake_model.inference_zero_shot = fake_inference

    ref_audio = tmp_path / "ref.wav"
    _make_wav_writer()(ref_audio, torch.randn(1, 24000), 24000)

    long_voice_id = "a" * 64

    voice_profile = SimpleNamespace(
        voice_id=long_voice_id,
        reference_audio=ref_audio,
        reference_text="参考文本",
        sample_rate=24000,
    )

    adapter = CosyVoiceAdapter(
        model_name="fake",
        cache_dir=tmp_path / "cache",
        model=fake_model,
    )

    request = SynthesisRequest(text="测试文本", voice_profile=voice_profile)
    result = adapter.synthesize(request)

    assert result.audio_path.exists()

    cache_path_parts = result.audio_path.relative_to(tmp_path / "cache").parts
    voice_dir = cache_path_parts[0]

    assert len(voice_dir) == 16, f"Voice directory should be 16 hex chars, got {len(voice_dir)}: {voice_dir}"
    assert all(c in "0123456789abcdef" for c in voice_dir), f"Voice directory should be hex, got: {voice_dir}"
    assert long_voice_id not in str(result.audio_path), "Raw voice_id should not appear in cache path"


def test_atomic_cache_write_on_failure(tmp_path, monkeypatch):
    """测试合成失败时不留下部分 WAV 文件（原子写入）。"""
    monkeypatch.setitem(sys.modules, "torchaudio", SimpleNamespace(save=_make_wav_writer()))

    fake_model = Mock()
    fake_model.sample_rate = 24000

    def fake_inference(*args, **kwargs):
        num_samples = 24000
        t = torch.linspace(0, 1, num_samples)
        audio_tensor = (0.3 * torch.sin(2 * torch.pi * 440 * t)).unsqueeze(0)
        yield {"tts_speech": audio_tensor}

    fake_model.inference_zero_shot = fake_inference

    ref_audio = tmp_path / "ref.wav"
    _make_wav_writer()(ref_audio, torch.randn(1, 24000), 24000)

    voice_profile = SimpleNamespace(
        voice_id="test_voice",
        reference_audio=ref_audio,
        reference_text="参考文本",
        sample_rate=24000,
    )

    adapter = CosyVoiceAdapter(
        model_name="fake",
        cache_dir=tmp_path / "cache",
        model=fake_model,
    )

    def failing_save(filepath, waveform, sample_rate):
        with open(filepath, "wb") as f:
            f.write(b"partial_wav_data")
        raise OSError("Disk full")

    monkeypatch.setattr("torchaudio.save", failing_save, raising=False)
    monkeypatch.setattr(adapter, "_save_wav", failing_save, raising=False)

    request = SynthesisRequest(text="测试文本", voice_profile=voice_profile)

    with pytest.raises(RuntimeError):
        adapter.synthesize(request)

    cache_dir = tmp_path / "cache"
    if cache_dir.exists():
        wav_files = list(cache_dir.rglob("*.wav"))
        assert len(wav_files) == 0, f"No WAV files should exist after failed synthesis, found: {wav_files}"


def test_cache_hit_reports_cached_sample_rate(tmp_path, monkeypatch):
    """测试缓存命中时报告缓存 WAV 的采样率，不重复调用推理。"""
    monkeypatch.setitem(sys.modules, "torchaudio", SimpleNamespace(save=_make_wav_writer()))

    fake_model = Mock()
    fake_model.sample_rate = 24000

    def fake_inference(*args, **kwargs):
        num_samples = 24000
        t = torch.linspace(0, 1, num_samples)
        audio_tensor = (0.3 * torch.sin(2 * torch.pi * 440 * t)).unsqueeze(0)
        yield {"tts_speech": audio_tensor}

    fake_model.inference_zero_shot = Mock(side_effect=fake_inference)

    ref_audio = tmp_path / "ref.wav"
    _make_wav_writer()(ref_audio, torch.randn(1, 24000), 24000)

    voice_profile = SimpleNamespace(
        voice_id="test_voice",
        reference_audio=ref_audio,
        reference_text="参考文本",
        sample_rate=24000,
    )

    adapter = CosyVoiceAdapter(
        model_name="fake",
        cache_dir=tmp_path / "cache",
        model=fake_model,
    )

    request = SynthesisRequest(text="测试文本", voice_profile=voice_profile)

    result1 = adapter.synthesize(request)
    assert result1.from_cache is False
    assert result1.sample_rate == 24000

    fake_model.sample_rate = 22050

    result2 = adapter.synthesize(request)
    assert result2.from_cache is True, "Second synthesis should be from cache"
    assert result2.sample_rate == 24000, "Cached result should report original WAV sample rate, not model's"
    assert fake_model.inference_zero_shot.call_count == 1, "Inference should only be called once"


def test_voice_profile_reference_text_schema():
    """测试 VoiceProfile.reference_text 字段的存储和必需性。"""
    ref_audio = Path("/fake/path/reference.wav")
    reference_text = "这是用于零样本克隆的参考音频文本。"

    profile = VoiceProfile(
        voice_id="test_voice",
        reference_audio=ref_audio,
        reference_text=reference_text,
        sample_rate=24000,
        language="zh-CN",
    )

    assert profile.reference_text == reference_text

    with pytest.raises(TypeError):
        VoiceProfile(
            voice_id="test_voice",
            reference_audio=ref_audio,
            sample_rate=24000,
            language="zh-CN",
        )


@pytest.fixture
def adapter(tmp_path):
    """创建 CosyVoiceAdapter 实例。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    cache_dir = tmp_path / "tts_cache"
    try:
        return CosyVoiceAdapter(
            model_name="FunAudioLLM/Fun-CosyVoice3-0.5B-2512",
            cache_dir=cache_dir,
        )
    except Exception as e:
        pytest.skip(f"无法加载 CosyVoice 模型: {e}")


@pytest.fixture
def voice_profile(tmp_path):
    """创建测试用声音配置。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    import soundfile as sf

    ref_audio_path = tmp_path / "reference.wav"
    duration = 15.0
    sample_rate = 22050
    num_samples = int(duration * sample_rate)
    audio = 0.3 * np.sin(2 * np.pi * 200 * np.linspace(0, duration, num_samples))
    sf.write(ref_audio_path, audio, sample_rate)

    return VoiceProfile(
        voice_id="test_voice_001",
        reference_audio=ref_audio_path,
        reference_text="参考音频文本内容。",
        sample_rate=sample_rate,
        language="zh-CN",
    )


def test_synthesis_cache_key_consistency(voice_profile):
    """测试相同输入产生相同缓存键。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    request1 = SynthesisRequest(
        text="今天天气很好。",
        voice_profile=voice_profile,
        emotion="happy",
        speed=1.0,
        sentence_id="sent_001",
        text_version=1,
    )

    request2 = SynthesisRequest(
        text="今天天气很好。",
        voice_profile=voice_profile,
        emotion="happy",
        speed=1.0,
        sentence_id="sent_001",
        text_version=1,
    )

    assert request1.cache_key() == request2.cache_key()


def test_synthesis_cache_key_different_text(voice_profile):
    """测试不同文本产生不同缓存键。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    request1 = SynthesisRequest(
        text="今天天气很好。",
        voice_profile=voice_profile,
    )

    request2 = SynthesisRequest(
        text="明天会下雨。",
        voice_profile=voice_profile,
    )

    assert request1.cache_key() != request2.cache_key()


def test_synthesis_cache_key_different_emotion(voice_profile):
    """测试不同情绪产生不同缓存键。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    request1 = SynthesisRequest(
        text="今天天气很好。",
        voice_profile=voice_profile,
        emotion="happy",
    )

    request2 = SynthesisRequest(
        text="今天天气很好。",
        voice_profile=voice_profile,
        emotion="sad",
    )

    assert request1.cache_key() != request2.cache_key()


def test_synthesis_cache_key_different_speed(voice_profile):
    """测试不同语速产生不同缓存键。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    request1 = SynthesisRequest(
        text="今天天气很好。",
        voice_profile=voice_profile,
        speed=1.0,
    )

    request2 = SynthesisRequest(
        text="今天天气很好。",
        voice_profile=voice_profile,
        speed=1.5,
    )

    assert request1.cache_key() != request2.cache_key()


def test_synthesis_cache_key_different_version(voice_profile):
    """测试不同文本版本产生不同缓存键。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    request1 = SynthesisRequest(
        text="今天天气很好。",
        voice_profile=voice_profile,
        text_version=1,
    )

    request2 = SynthesisRequest(
        text="今天天气很好。",
        voice_profile=voice_profile,
        text_version=2,
    )

    assert request1.cache_key() != request2.cache_key()


def test_synthesis_cache_key_different_voice(tmp_path):
    """测试不同声音产生不同缓存键。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    import soundfile as sf

    ref_audio1 = tmp_path / "voice1.wav"
    ref_audio2 = tmp_path / "voice2.wav"

    duration = 15.0
    sample_rate = 22050
    num_samples = int(duration * sample_rate)
    audio = 0.3 * np.sin(2 * np.pi * 200 * np.linspace(0, duration, num_samples))

    sf.write(ref_audio1, audio, sample_rate)
    sf.write(ref_audio2, audio, sample_rate)

    voice1 = VoiceProfile(
        voice_id="voice_001",
        reference_audio=ref_audio1,
        reference_text="第一个参考文本。",
        sample_rate=sample_rate,
    )

    voice2 = VoiceProfile(
        voice_id="voice_002",
        reference_audio=ref_audio2,
        reference_text="第二个参考文本。",
        sample_rate=sample_rate,
    )

    request1 = SynthesisRequest(text="测试", voice_profile=voice1)
    request2 = SynthesisRequest(text="测试", voice_profile=voice2)

    assert request1.cache_key() != request2.cache_key()


def test_synthesis_request_validation_empty_text(voice_profile):
    """测试空文本验证。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    with pytest.raises(ValueError, match="文本不能为空"):
        SynthesisRequest(
            text="   ",
            voice_profile=voice_profile,
        )


def test_synthesis_request_validation_invalid_speed(voice_profile):
    """测试无效语速验证。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    with pytest.raises(ValueError, match="语速必须在"):
        SynthesisRequest(
            text="测试",
            voice_profile=voice_profile,
            speed=0.3,
        )

    with pytest.raises(ValueError, match="语速必须在"):
        SynthesisRequest(
            text="测试",
            voice_profile=voice_profile,
            speed=2.5,
        )


def test_synthesis_result_validation_invalid_duration():
    """测试合成结果验证（无效时长）。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    with pytest.raises(ValueError, match="音频时长必须"):
        SynthesisResult(
            audio_path=Path("test.wav"),
            duration=-1.0,
            sample_rate=22050,
            cache_key="test_key",
        )


def test_synthesis_result_validation_invalid_sample_rate():
    """测试合成结果验证（无效采样率）。"""
    if not LIBROSA_AVAILABLE:
        pytest.skip("librosa 未安装")

    with pytest.raises(ValueError, match="采样率必须"):
        SynthesisResult(
            audio_path=Path("test.wav"),
            duration=5.0,
            sample_rate=0,
            cache_key="test_key",
        )


def test_cache_stats(tmp_path, monkeypatch):
    """测试缓存统计（使用注入模型，避免加载真实模型）。"""
    monkeypatch.setitem(sys.modules, "torchaudio", None)

    fake_model = Mock()
    fake_model.sample_rate = 24000

    cache_dir = tmp_path / "tts_cache"
    adapter = CosyVoiceAdapter(
        model_name="fake",
        cache_dir=cache_dir,
        model=fake_model,
    )

    stats = adapter.get_cache_stats()

    assert "total_files" in stats
    assert "total_size_mb" in stats
    assert "cache_dir" in stats
    assert stats["total_files"] == 0


def test_clear_cache(tmp_path, monkeypatch):
    """测试清除缓存（使用注入模型，避免加载真实模型）。"""
    monkeypatch.setitem(sys.modules, "torchaudio", None)

    fake_model = Mock()
    fake_model.sample_rate = 24000

    cache_dir = tmp_path / "tts_cache"
    adapter = CosyVoiceAdapter(
        model_name="fake",
        cache_dir=cache_dir,
        model=fake_model,
    )

    adapter.clear_cache()

    stats = adapter.get_cache_stats()
    assert stats["total_files"] == 0
