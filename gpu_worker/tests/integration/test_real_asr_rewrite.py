"""G3-2 实际模型集成测试：Whisper ASR + Qwen 改写。

验证 WhisperAdapter 和 QwenAdapter 在真实模型下的集成行为。
"""
import os
import sys
import tomllib
from pathlib import Path

import pytest

# 确保可以导入 worker 包
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from worker.capabilities.asr.whisper_adapter import WhisperAdapter
from worker.capabilities.copywriting.qwen_adapter import QwenAdapter
from worker.capabilities.copywriting.schemas import Emotion, RewriteRequest


def test_real_model_marker_registered():
    """验证 pytest 已注册 real_model 标记。"""
    pyproject_path = Path(__file__).parent.parent.parent / "pyproject.toml"
    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

    markers_list = data.get("tool", {}).get("pytest", {}).get("ini_options", {}).get("markers", [])
    # 提取标记名称（冒号前的部分）
    registered_markers = {m.split(":")[0].strip() for m in markers_list}

    assert "real_model" in registered_markers, (
        "pytest 配置缺少 real_model 标记。"
        "请在 pyproject.toml [tool.pytest.ini_options] 添加：\n"
        'markers = ["real_model: tests requiring GPU and production model weights"]'
    )


def test_torch_dependency_pinned():
    """验证 torch==2.12.1 已声明。"""
    pyproject_path = Path(__file__).parent.parent.parent / "pyproject.toml"
    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

    deps = data.get("project", {}).get("dependencies", [])
    assert "torch==2.12.1" in deps, (
        "pyproject.toml [project].dependencies 缺少 torch==2.12.1"
    )


def test_transformers_dependency_pinned():
    """验证 CosyVoice3 2512 兼容的 transformers 已声明。"""
    pyproject_path = Path(__file__).parent.parent.parent / "pyproject.toml"
    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

    deps = data.get("project", {}).get("dependencies", [])
    assert "transformers==4.51.3" in deps, (
        "pyproject.toml [project].dependencies 缺少 transformers==4.51.3"
    )


def test_openai_whisper_dependency_pinned():
    """验证 openai-whisper==20250625 已声明。"""
    pyproject_path = Path(__file__).parent.parent.parent / "pyproject.toml"
    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

    deps = data.get("project", {}).get("dependencies", [])
    assert "openai-whisper==20250625" in deps, (
        "pyproject.toml [project].dependencies 缺少 openai-whisper==20250625"
    )


@pytest.mark.real_model
def test_whisper_qwen_chinese_transcription_and_rewrite():
    """真实模型烟雾测试：中文转写 + 改写 + 情绪标注。

    需要环境变量：
    - KOUBOO_REAL_ASR_AUDIO: 测试音频路径
    - WHISPER_MODEL_NAME: Whisper 模型名称（如 base）
    - QWEN_MODEL_PATH: Qwen 模型路径
    - GPU_DEVICE: GPU 设备（如 cuda）
    """
    # 检查所有必需的环境变量
    required_vars = [
        "KOUBOO_REAL_ASR_AUDIO",
        "WHISPER_MODEL_NAME",
        "QWEN_MODEL_PATH",
        "GPU_DEVICE",
    ]
    missing = [var for var in required_vars if not os.getenv(var)]

    if missing:
        pytest.skip(
            f"缺少环境变量，跳过真实模型测试: {', '.join(missing)}"
        )

    audio_path = Path(os.environ["KOUBOO_REAL_ASR_AUDIO"])
    whisper_model = os.environ["WHISPER_MODEL_NAME"]
    qwen_model = os.environ["QWEN_MODEL_PATH"]
    device = os.environ["GPU_DEVICE"]

    # 验证音频文件存在
    assert audio_path.exists(), f"音频文件不存在: {audio_path}"

    # 1. Whisper 转写（带词级时间戳）
    whisper = WhisperAdapter(model_size=whisper_model, device=device)
    transcription = whisper.transcribe(
        audio_path=audio_path,
        language="zh",
        word_timestamps=True,
    )

    # 验证转写结果非空
    assert transcription.text, "转写文本为空"
    assert transcription.segments, "转写片段为空"

    # 验证词级时间戳存在且具体
    first_segment = transcription.segments[0]
    assert first_segment.words, "第一个片段缺少词级时间戳"

    first_word = first_segment.words[0]
    assert first_word.word, "第一个词的文本为空"
    assert first_word.start >= 0.0, "词起始时间无效"
    assert first_word.end > first_word.start, "词结束时间无效"

    # 2. Qwen 改写单个句子
    original_sentence = transcription.segments[0].text.strip()

    qwen = QwenAdapter(
        model_name=qwen_model,
        enable_thinking=False,
        device=device,
    )

    rewrite_result = qwen.rewrite(
        RewriteRequest(
            sentences=[original_sentence],
            style_prompt="更口语化",
            preserve_emotion=False,
        )
    )

    # 验证改写结果
    assert len(rewrite_result.rewritten_sentences) == 1, "改写句子数量不正确"
    rewritten = rewrite_result.rewritten_sentences[0]
    assert rewritten, "改写后的句子为空"

    # 验证情绪标注
    assert len(rewrite_result.emotions) == 1, "情绪数量不正确"
    emotion = rewrite_result.emotions[0]
    assert isinstance(emotion, Emotion), f"情绪类型错误: {type(emotion)}"

    # 验证情绪是有效枚举值
    valid_emotions = {e.value for e in Emotion}
    assert emotion.value in valid_emotions, f"无效情绪值: {emotion.value}"
