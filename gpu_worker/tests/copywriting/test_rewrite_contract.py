"""
改写合同测试。

验证 QwenAdapter 的文案改写能力：
- 结构化 JSON 输出
- 整篇/单句改写
- 风格提示应用
- 情绪保留/重新推断
- 错误处理
"""

import pytest
from unittest.mock import Mock, patch
import torch
from worker.capabilities.copywriting.qwen_adapter import QwenAdapter
from worker.capabilities.copywriting.schemas import Emotion, RewriteRequest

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


def test_qwen_inject_rewrite_contract():
    """测试注入模型调用 rewrite 使用 chat template、deterministic generation 和 trim prompt tokens"""
    input_ids = torch.tensor([[10, 20, 30]])
    generated_ids = torch.tensor([[10, 20, 30, 40, 50]])

    fake_tokenizer = Mock()
    fake_tokenizer.apply_chat_template.return_value = "prompt"

    # Tokenizer batch object that .to(device) returns itself and has .input_ids
    fake_batch = FakeBatch({"input_ids": input_ids})
    fake_tokenizer.return_value = fake_batch

    fake_tokenizer.batch_decode.return_value = [
        '{"rewritten_sentences": ["改写1", "改写2"], "emotions": ["neutral", "unknown_emotion"], "confidence": 0.9}'
    ]

    fake_model = Mock()
    fake_model.generate.return_value = generated_ids

    adapter = QwenAdapter(model=fake_model, tokenizer=fake_tokenizer, device="cpu", enable_thinking=False)
    request = RewriteRequest(sentences=["原句1", "原句2"], style_prompt="更生动")
    result = adapter.rewrite(request)

    # Assert chat template kwargs
    fake_tokenizer.apply_chat_template.assert_called_once()
    call_args = fake_tokenizer.apply_chat_template.call_args
    assert call_args[1]["tokenize"] is False
    assert call_args[1]["add_generation_prompt"] is True
    assert call_args[1].get("enable_thinking") is False

    messages = call_args[0][0]
    assert messages[0]["role"] == "user"
    assert "原句1" in messages[0]["content"]
    assert "原句2" in messages[0]["content"]

    # Assert deterministic generation kwargs
    gen_kwargs = fake_model.generate.call_args.kwargs
    assert gen_kwargs["do_sample"] is False
    assert gen_kwargs["temperature"] is None
    assert gen_kwargs["top_p"] is None

    # Assert decoded new-token slice (trimmed prompt tokens)
    decoded_tokens = fake_tokenizer.batch_decode.call_args[0][0]
    assert torch.equal(decoded_tokens[0], torch.tensor([40, 50]))

    # Assert parsed sentence count
    assert len(result.rewritten_sentences) == 2
    assert result.rewritten_sentences == ["改写1", "改写2"]

    # Assert unknown emotion normalized to NEUTRAL
    assert result.emotions == [Emotion.NEUTRAL, Emotion.NEUTRAL]


def test_qwen_lazy_load_contract():
    """测试惰性加载：构造时不加载，首次推理时加载且复用"""
    fake_tokenizer = Mock()
    fake_tokenizer.apply_chat_template.return_value = "prompt"

    # Tokenizer batch object that .to(device) returns itself and has .input_ids
    fake_batch = FakeBatch({"input_ids": torch.tensor([[10, 20, 30]])})
    fake_tokenizer.return_value = fake_batch

    fake_tokenizer.batch_decode.return_value = [
        '{"rewritten_sentences": ["惰性"], "emotions": ["neutral"], "confidence": 0.85}'
    ]

    fake_model = Mock()
    fake_model.generate.return_value = torch.tensor([[10, 20, 30, 40, 50]])

    with patch("transformers.AutoTokenizer.from_pretrained") as mock_tok, \
         patch("transformers.AutoModelForCausalLM.from_pretrained") as mock_mdl:

        mock_tok.return_value = fake_tokenizer
        mock_mdl.return_value = fake_model

        adapter = QwenAdapter(model_name="Qwen/Qwen3-4B", device="cpu")
        mock_tok.assert_not_called()
        mock_mdl.assert_not_called()

        request = RewriteRequest(sentences=["测试"])
        adapter.rewrite(request)

        mock_tok.assert_called_once_with(
            "Qwen/Qwen3-4B", trust_remote_code=True
        )
        mock_mdl.assert_called_once_with(
            "Qwen/Qwen3-4B",
            torch_dtype="auto",
            device_map="cpu",
        )

        adapter.rewrite(request)
        assert mock_tok.call_count == 1
        assert mock_mdl.call_count == 1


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


def test_rewrite_single_sentence(adapter):
    """测试单句改写。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = RewriteRequest(
        sentences=["今天的天气非常好。"],
        style_prompt="更口语化"
    )
    result = adapter.rewrite(request)

    assert len(result.rewritten_sentences) == 1
    assert len(result.emotions) == 1
    assert result.rewritten_sentences[0] != request.sentences[0]  # 应该有变化
    assert 0 <= result.confidence <= 1


def test_rewrite_multiple_sentences(adapter):
    """测试多句改写。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = RewriteRequest(
        sentences=[
            "今天天气很好。",
            "明天会下雨。",
            "我们需要带伞。",
        ],
        style_prompt="更生动"
    )
    result = adapter.rewrite(request)

    assert len(result.rewritten_sentences) == 3
    assert len(result.emotions) == 3
    assert all(isinstance(e, Emotion) for e in result.emotions)


def test_rewrite_preserves_sentence_count(adapter):
    """测试改写保持句子数量。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    original_sentences = [
        "第一句话。",
        "第二句话。",
        "第三句话。",
    ]
    request = RewriteRequest(sentences=original_sentences)
    result = adapter.rewrite(request)

    # 句子数量必须一致
    assert len(result.rewritten_sentences) == len(original_sentences)
    assert len(result.emotions) == len(original_sentences)


def test_rewrite_with_style_prompt(adapter):
    """测试风格提示应用。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    original = ["您好，请问有什么可以帮助您的吗？"]

    # 正式风格
    formal_request = RewriteRequest(
        sentences=original,
        style_prompt="保持正式"
    )
    formal_result = adapter.rewrite(formal_request)

    # 口语风格
    casual_request = RewriteRequest(
        sentences=original,
        style_prompt="更口语化、更随意"
    )
    casual_result = adapter.rewrite(casual_request)

    # 两种风格应该产生不同结果
    assert formal_result.rewritten_sentences[0] != casual_result.rewritten_sentences[0]


def test_rewrite_preserve_emotion(adapter):
    """测试情绪保留选项。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = RewriteRequest(
        sentences=["今天真开心！"],
        preserve_emotion=True
    )
    result = adapter.rewrite(request)

    # 当 preserve_emotion=True 时，应尽量保持原情绪
    # （这里我们只验证功能不报错，具体保留逻辑由实现决定）
    assert len(result.emotions) == 1
    assert isinstance(result.emotions[0], Emotion)


def test_rewrite_infer_new_emotion(adapter):
    """测试重新推断情绪。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = RewriteRequest(
        sentences=["这件事情很糟糕。"],
        preserve_emotion=False
    )
    result = adapter.rewrite(request)

    # 应该推断出负面情绪
    assert result.emotions[0] in {
        Emotion.SAD,
        Emotion.ANGRY,
        Emotion.DISGUSTED,
    }


def test_rewrite_empty_input(adapter):
    """测试空输入处理。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = RewriteRequest(sentences=[])

    with pytest.raises(ValueError, match="至少需要一个句子"):
        adapter.rewrite(request)


def test_rewrite_very_long_input(adapter):
    """测试超长输入处理。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    # 每句 100 字，共 50 句 = 5000 字
    long_sentences = ["这是一个很长的句子" + "字" * 90] * 50
    request = RewriteRequest(sentences=long_sentences)

    with pytest.raises(ValueError, match="输入过长"):
        adapter.rewrite(request)


def test_rewrite_output_is_structured_json(adapter):
    """测试输出是结构化 JSON（通过 dataclass 验证）。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = RewriteRequest(sentences=["测试句子。"])
    result = adapter.rewrite(request)

    # RewriteResult dataclass 的 __post_init__ 会验证结构
    assert hasattr(result, "rewritten_sentences")
    assert hasattr(result, "emotions")
    assert hasattr(result, "confidence")


def test_rewrite_sentences_match_emotions(adapter):
    """测试改写句子与情绪一一对应。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = RewriteRequest(sentences=[
        "第一句。",
        "第二句。",
        "第三句。",
    ])
    result = adapter.rewrite(request)

    # dataclass __post_init__ 会验证，但我们显式测试
    assert len(result.rewritten_sentences) == len(result.emotions)


def test_rewrite_confidence_range(adapter):
    """测试置信度范围合法性。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = RewriteRequest(sentences=["测试句子。"])
    result = adapter.rewrite(request)

    assert 0 <= result.confidence <= 1
    assert isinstance(result.confidence, float)


def test_rewrite_non_thinking_mode(adapter):
    """测试使用 non-thinking 模式（快速推理）。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    # 验证 adapter 配置为 non-thinking 模式
    assert not adapter.enable_thinking, "应使用 non-thinking 模式"

    request = RewriteRequest(sentences=["今天天气很好。"])
    result = adapter.rewrite(request)

    # 快速模式应在合理时间内返回
    assert len(result.rewritten_sentences) == 1


def test_rewrite_idempotency_with_same_style(adapter):
    """测试相同风格的改写幂等性（应产生相似但可能不完全相同的结果）。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    request = RewriteRequest(
        sentences=["今天天气很好。"],
        style_prompt="更生动"
    )

    result1 = adapter.rewrite(request)
    result2 = adapter.rewrite(request)

    # 两次改写应该都成功
    assert len(result1.rewritten_sentences) == 1
    assert len(result2.rewritten_sentences) == 1

    # 注意：由于 LLM 的随机性，两次结果可能不同，这是正常的
    # 我们只验证功能正常，不强制要求完全相同


def test_rewrite_invalid_output_rejection(adapter):
    """测试非法输出被拒绝（由 dataclass 验证）。"""
    if not TRANSFORMERS_AVAILABLE:
        pytest.skip("transformers 未安装")

    from worker.capabilities.copywriting.schemas import RewriteResult

    # 测试句子与情绪数量不匹配
    with pytest.raises(ValueError, match="句子数量.*与情绪数量.*不匹配"):
        RewriteResult(
            rewritten_sentences=["句子1", "句子2"],
            emotions=[Emotion.NEUTRAL],  # 数量不匹配
            confidence=0.9
        )

    # 测试置信度超出范围
    with pytest.raises(ValueError, match="置信度必须在.*范围内"):
        RewriteResult(
            rewritten_sentences=["句子1"],
            emotions=[Emotion.NEUTRAL],
            confidence=1.5  # 超出范围
        )
