"""
情绪标注合同测试。

验证 QwenAdapter 的情绪推断能力：
- 结构化 JSON 输出
- 情绪受控枚举约束
- 批量句子处理
- 错误处理
"""

import pytest
from unittest.mock import Mock
import torch
from worker.capabilities.copywriting.qwen_adapter import QwenAdapter
from worker.capabilities.copywriting.schemas import Emotion, EmotionTagRequest

# 检查 transformers 是否可用
try:
    import transformers  # noqa: F401
    TRANSFORMERS_AVAILABLE = True
except ImportError:
    TRANSFORMERS_AVAILABLE = False


class FakeBatch(dict):
    """Mapping-compatible fake tokenizer batch for testing."""
    def to(self, device):
        return self

    @property
    def input_ids(self):
        return self["input_ids"]


def test_qwen_emotion_contract():
    """测试情绪标注使用确定性生成并标准化未知情绪为 NEUTRAL"""
    fake_tokenizer = Mock()
    fake_tokenizer.apply_chat_template.return_value = "prompt"

    # Tokenizer batch object
    fake_batch = FakeBatch({"input_ids": torch.tensor([[1]])})
    fake_tokenizer.return_value = fake_batch

    fake_tokenizer.batch_decode.return_value = [
        '{"emotions": ["happy", "confused", "angry"], "confidence": 0.85}'
    ]

    fake_model = Mock()
    fake_model.generate.return_value = torch.tensor([[1, 2, 3]])

    adapter = QwenAdapter(model=fake_model, tokenizer=fake_tokenizer, device="cpu")
    request = EmotionTagRequest(sentences=["句1", "句2", "句3"])
    result = adapter.tag_emotion(request)

    # Assert deterministic generation
    call_kwargs = fake_model.generate.call_args.kwargs
    assert call_kwargs["do_sample"] is False
    assert call_kwargs["temperature"] is None
    assert call_kwargs["top_p"] is None

    # Assert matching count
    assert len(result.emotions) == 3

    # Assert allowed emotions preserved and unknown normalized to NEUTRAL
    assert result.emotions[0] == Emotion.HAPPY
    assert result.emotions[1] == Emotion.NEUTRAL  # "confused" unknown → NEUTRAL
    assert result.emotions[2] == Emotion.ANGRY


@pytest.fixture
def adapter():
    """创建 QwenAdapter 实例。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    # 检查是否有 GPU 和模型
    try:
        import torch
        if not torch.cuda.is_available():
            pytest.skip("CUDA 不可用，跳过测试")

        # 尝试创建 adapter（可能会因为模型未下载而失败）
        return QwenAdapter(model_name="Qwen/Qwen2.5-3B-Instruct")
    except Exception as e:
        pytest.skip(f"无法加载模型: {e}")


def test_emotion_tag_single_sentence(adapter):
    """测试单句情绪标注。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = EmotionTagRequest(sentences=["今天天气真好！"])
    result = adapter.tag_emotion(request)

    assert len(result.emotions) == 1
    assert isinstance(result.emotions[0], Emotion)
    assert 0 <= result.confidence <= 1


def test_emotion_tag_multiple_sentences(adapter):
    """测试多句情绪标注。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = EmotionTagRequest(sentences=[
        "今天真是太开心了！",
        "这件事让我很生气。",
        "天气不错。",
    ])
    result = adapter.tag_emotion(request)

    assert len(result.emotions) == 3
    assert all(isinstance(e, Emotion) for e in result.emotions)
    assert 0 <= result.confidence <= 1


def test_emotion_tag_output_is_valid_enum(adapter):
    """测试情绪输出必须是有效枚举值。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = EmotionTagRequest(sentences=[
        "太棒了！",
        "真可怕。",
        "我很平静。",
    ])
    result = adapter.tag_emotion(request)

    # 所有输出必须是 Emotion 枚举成员
    valid_emotions = set(Emotion)
    for emotion in result.emotions:
        assert emotion in valid_emotions


def test_emotion_tag_happy_sentiment(adapter):
    """测试积极情绪识别。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = EmotionTagRequest(sentences=[
        "今天中了彩票，太开心了！",
        "见到老朋友真高兴！",
    ])
    result = adapter.tag_emotion(request)

    # 预期识别为 happy（允许一定容错）
    happy_count = sum(1 for e in result.emotions if e == Emotion.HAPPY)
    assert happy_count >= 1, "至少一句应识别为开心"


def test_emotion_tag_angry_sentiment(adapter):
    """测试愤怒情绪识别。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = EmotionTagRequest(sentences=[
        "你怎么能这样对我！太过分了！",
    ])
    result = adapter.tag_emotion(request)

    # 预期识别为 angry 或 disgusted（强烈负面情绪）
    assert result.emotions[0] in {Emotion.ANGRY, Emotion.DISGUSTED}


def test_emotion_tag_neutral_default(adapter):
    """测试中性句子默认情绪。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = EmotionTagRequest(sentences=[
        "今天是星期三。",
        "会议在下午三点。",
    ])
    result = adapter.tag_emotion(request)

    # 预期识别为 neutral（陈述句）
    neutral_count = sum(1 for e in result.emotions if e == Emotion.NEUTRAL)
    assert neutral_count >= 1, "至少一句应识别为中性"


def test_emotion_tag_empty_input(adapter):
    """测试空输入处理。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = EmotionTagRequest(sentences=[])

    with pytest.raises(ValueError, match="至少需要一个句子"):
        adapter.tag_emotion(request)


def test_emotion_tag_very_long_input(adapter):
    """测试超长输入处理。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    # 每句 100 字，共 50 句 = 5000 字
    long_sentences = ["这是一个很长的句子" + "字" * 90] * 50
    request = EmotionTagRequest(sentences=long_sentences)

    with pytest.raises(ValueError, match="输入过长"):
        adapter.tag_emotion(request)


def test_emotion_tag_confidence_range(adapter):
    """测试置信度范围合法性。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = EmotionTagRequest(sentences=[
        "今天天气很好。",
        "明天会下雨吗？",
    ])
    result = adapter.tag_emotion(request)

    assert 0 <= result.confidence <= 1
    assert isinstance(result.confidence, float)


def test_emotion_tag_non_thinking_mode(adapter):
    """测试使用 non-thinking 模式（快速推理）。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    # 验证 adapter 配置为 non-thinking 模式
    assert not adapter.enable_thinking, "应使用 non-thinking 模式"

    request = EmotionTagRequest(sentences=["今天真开心！"])
    result = adapter.tag_emotion(request)

    # 快速模式应在合理时间内返回
    assert len(result.emotions) == 1
