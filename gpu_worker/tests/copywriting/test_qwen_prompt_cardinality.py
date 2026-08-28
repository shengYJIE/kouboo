"""
测试 Qwen 改写 prompt 的输出基数约束。

验证 prompt 示例中的输出数量与输入数量严格一致，
防止模型因静态的两项示例而生成错误数量的输出。
"""

import json

from worker.capabilities.copywriting.qwen_adapter import QwenAdapter
from worker.capabilities.copywriting.schemas import RewriteRequest


def test_rewrite_prompt_single_input_shows_single_output_example():
    """
    给定一个输入句子时，prompt 示例应显示恰好一个输出，
    不应出现"句子1", "句子2"的多项示例或省略号。
    """
    adapter = QwenAdapter()
    request = RewriteRequest(
        sentences=["你好,我是丁真"],
        style_prompt="更口语化",
    )

    prompt = adapter._build_rewrite_prompt(request)

    assert '"rewritten_sentences": ["改写后的句子"]' in prompt
    assert "..." not in prompt
    assert "（1 个）" in prompt


def test_rewrite_prompt_multiple_inputs_show_matching_count():
    """
    给定 N 个输入句子时，prompt 示例应显示恰好 N 个输出，
    不应多于或少于输入数量。
    """
    adapter = QwenAdapter()
    request = RewriteRequest(
        sentences=["句子A", "句子B", "句子C"],
        style_prompt="专业化",
    )

    prompt = adapter._build_rewrite_prompt(request)

    expected = json.dumps(
        ["改写后的句子1", "改写后的句子2", "改写后的句子3"],
        ensure_ascii=False,
    )
    assert f'"rewritten_sentences": {expected}' in prompt
    assert "..." not in prompt
    assert "（3 个）" in prompt
