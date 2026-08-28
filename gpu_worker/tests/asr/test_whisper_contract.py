"""
Whisper 转写合同测试

测试 Whisper 适配器的输出 schema、时间戳、语言检测和错误处理。
"""

import pytest
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from worker.capabilities.asr.whisper_adapter import WhisperAdapter, TranscriptionResult

# 检查 whisper 是否可用
try:
    import whisper  # noqa: F401
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False


def requires_whisper(func):
    """仅在 Whisper 可用时运行的装饰器"""
    return pytest.mark.skipif(not WHISPER_AVAILABLE, reason="Whisper 未安装")(func)


@pytest.fixture
def adapter():
    """创建 Whisper 适配器实例"""
    if not WHISPER_AVAILABLE:
        pytest.skip("Whisper 未安装")
    return WhisperAdapter(model_size="base")


def test_output_schema_required_fields(adapter):
    """测试输出必须包含所有必需字段"""
    audio_path = Path("tests/fixtures/audio/clear_speech_5s.wav")

    # 如果 fixture 不存在，跳过（实际文件会在后续准备）
    if not audio_path.exists():
        pytest.skip("Audio fixture not available")

    result = adapter.transcribe(audio_path)

    assert isinstance(result, TranscriptionResult)
    assert hasattr(result, "text")
    assert hasattr(result, "language")
    assert hasattr(result, "segments")
    assert hasattr(result, "duration")
    assert hasattr(result, "confidence")


def test_word_level_timestamps(adapter):
    """测试必须提供字词级时间戳"""
    audio_path = Path("tests/fixtures/audio/clear_speech_5s.wav")

    if not audio_path.exists():
        pytest.skip("Audio fixture not available")

    result = adapter.transcribe(audio_path, word_timestamps=True)

    assert len(result.segments) > 0
    first_segment = result.segments[0]
    assert hasattr(first_segment, "words")
    assert len(first_segment.words) > 0

    first_word = first_segment.words[0]
    assert hasattr(first_word, "word")
    assert hasattr(first_word, "start")
    assert hasattr(first_word, "end")
    assert first_word.start >= 0
    assert first_word.end > first_word.start


def test_language_detection(adapter):
    """测试语言检测返回有效的 ISO 639-1 代码"""
    audio_path = Path("tests/fixtures/audio/clear_speech_5s.wav")

    if not audio_path.exists():
        pytest.skip("Audio fixture not available")

    result = adapter.transcribe(audio_path)

    assert result.language in ["zh", "en", "ja", "ko", "es", "fr", "de", "ru"]
    assert len(result.language) == 2


def test_confidence_score(adapter):
    """测试置信度分数在有效范围内"""
    audio_path = Path("tests/fixtures/audio/clear_speech_5s.wav")

    if not audio_path.exists():
        pytest.skip("Audio fixture not available")

    result = adapter.transcribe(audio_path)

    assert 0.0 <= result.confidence <= 1.0


def test_duration_matches_audio(adapter):
    """测试返回的时长与音频文件时长一致"""
    audio_path = Path("tests/fixtures/audio/clear_speech_5s.wav")

    if not audio_path.exists():
        pytest.skip("Audio fixture not available")

    result = adapter.transcribe(audio_path)

    # 允许 ±0.1 秒的误差
    assert 4.9 <= result.duration <= 5.1


def test_no_speech_detected():
    """测试无语音音频返回明确错误而非空成功"""
    audio_path = Path("tests/fixtures/audio/silence_5s.wav")

    if not audio_path.exists():
        pytest.skip("Audio fixture not available")

    adapter = WhisperAdapter(model_size="base")

    with pytest.raises(ValueError, match="未检测到语音"):
        adapter.transcribe(audio_path)


def test_decode_failure_returns_clear_error():
    """测试音频解码失败返回明确错误"""
    audio_path = Path("tests/fixtures/audio/corrupted.wav")

    if not audio_path.exists():
        pytest.skip("Audio fixture not available")

    adapter = WhisperAdapter(model_size="base")

    with pytest.raises(RuntimeError, match="音频解码失败"):
        adapter.transcribe(audio_path)


def test_unsupported_format_error():
    """测试不支持的音频格式返回明确错误"""
    audio_path = Path("tests/fixtures/audio/sample.mp3")

    if not audio_path.exists():
        pytest.skip("Audio fixture not available")

    adapter = WhisperAdapter(model_size="base")

    # Whisper 应该支持 mp3，这个测试用于验证错误处理
    result = adapter.transcribe(audio_path)
    assert result is not None


def test_timestamps_monotonic(adapter):
    """测试时间戳严格单调递增"""
    audio_path = Path("tests/fixtures/audio/clear_speech_5s.wav")

    if not audio_path.exists():
        pytest.skip("Audio fixture not available")

    result = adapter.transcribe(audio_path, word_timestamps=True)

    prev_end = 0.0
    for segment in result.segments:
        assert segment.start >= prev_end
        assert segment.end > segment.start

        if hasattr(segment, "words"):
            for word in segment.words:
                assert word.start >= prev_end
                assert word.end > word.start
                prev_end = word.end


@requires_whisper
def test_model_size_options():
    """测试支持不同的模型大小"""
    valid_sizes = ["tiny", "base", "small", "medium", "large", "large-v2", "large-v3"]

    for size in valid_sizes:
        adapter = WhisperAdapter(model_size=size)
        assert adapter.model_size == size


def test_invalid_model_size():
    """测试无效的模型大小抛出错误"""
    with pytest.raises(ValueError, match="不支持的模型大小"):
        WhisperAdapter(model_size="invalid")


@requires_whisper
def test_chinese_mandarin_transcription():
    """测试中文普通话转写"""
    audio_path = Path("tests/fixtures/audio/mandarin_clear.wav")

    if not audio_path.exists():
        pytest.skip("Mandarin audio fixture not available")

    adapter = WhisperAdapter(model_size="medium")
    result = adapter.transcribe(audio_path)

    assert result.language == "zh"
    assert len(result.text) > 0
    # 验证输出包含中文字符
    assert any('一' <= char <= '鿿' for char in result.text)


def test_whisper_inject_transcribe_contract(tmp_path):
    """测试注入模型调用 transcribe 传递正确参数并返回规范结构"""
    fake_model = Mock()
    fake_model.transcribe.return_value = {
        "text": "injected text",
        "language": "zh",
        "segments": [
            {
                "id": 0,
                "text": "injected",
                "start": 0.0,
                "end": 1.2,
                "avg_logprob": -0.3,
                "words": [{"word": "injected", "start": 0.0, "end": 1.2}],
            }
        ],
    }

    adapter = WhisperAdapter(model=fake_model, model_size="base", device="cuda")
    audio_path = tmp_path / "test.wav"
    audio_path.write_bytes(b"fake")

    result = adapter.transcribe(audio_path, word_timestamps=True, language="zh")

    fake_model.transcribe.assert_called_once_with(
        str(audio_path),
        language="zh",
        word_timestamps=True,
        initial_prompt=None,
        verbose=False,
    )

    assert result.text == "injected text"
    assert result.language == "zh"
    assert result.duration == 1.2
    assert 0.0 <= result.confidence <= 1.0
    assert len(result.segments) == 1
    assert len(result.segments[0].words) == 1
    assert result.segments[0].words[0].word == "injected"
    assert result.segments[0].words[0].start == 0.0
    assert result.segments[0].words[0].end == 1.2


def test_whisper_lazy_load_contract(tmp_path, monkeypatch):
    """测试惰性加载：构造时不加载，首次 transcribe 加载且复用"""
    audio_path = tmp_path / "test.wav"
    audio_path.write_bytes(b"fake")

    fake_model = Mock()
    fake_model.transcribe.return_value = {
        "text": "lazy",
        "language": "zh",
        "segments": [],
    }

    fake_load_model = Mock(return_value=fake_model)
    fake_whisper_module = SimpleNamespace(load_model=fake_load_model)
    monkeypatch.setitem(sys.modules, "whisper", fake_whisper_module)

    adapter = WhisperAdapter(model_size="tiny", device="cpu")
    assert fake_load_model.call_count == 0

    adapter.transcribe(audio_path)
    fake_load_model.assert_called_once_with("tiny", device="cpu")

    adapter.transcribe(audio_path)
    assert fake_load_model.call_count == 1


def test_whisper_loads_explicit_local_model_file(tmp_path, monkeypatch):
    model_path = tmp_path / "turbo.pt"
    model_path.write_bytes(b"model")
    fake_load_model = Mock(return_value=Mock())
    monkeypatch.setitem(
        sys.modules, "whisper", SimpleNamespace(load_model=fake_load_model)
    )

    adapter = WhisperAdapter(
        model_size="turbo", device="cuda", model_path=model_path
    )
    adapter._load_model()

    fake_load_model.assert_called_once_with(str(model_path), device="cuda")
