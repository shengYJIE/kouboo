import json
from unittest.mock import Mock

import pytest

from worker.capabilities.copywriting.qwen_adapter import QwenAdapter
from worker.capabilities.copywriting.schemas import (
    MarketingGenerationRequest,
    MarketingGenerationResult,
)
from worker.task_handlers import HANDLERS, HandlerContext


def test_marketing_prompt_contains_all_brief_fields():
    request = MarketingGenerationRequest(
        template="douyin_short_video",
        max_length=120,
        product_name="Coffee",
        selling_points="Low acid",
        target_audience="Office workers",
        promotion="Buy one get one",
        persona_style="Professional but warm",
    )
    prompt = QwenAdapter().build_marketing_prompt(request)
    for value in (
        "douyin_short_video",
        "120",
        "Coffee",
        "Low acid",
        "Office workers",
        "Buy one get one",
        "Professional but warm",
    ):
        assert value in prompt


def test_marketing_result_requires_nonempty_bounded_text():
    assert MarketingGenerationResult(generated_text="Usable copy", confidence=0.8)
    with pytest.raises(ValueError):
        MarketingGenerationResult(generated_text="", confidence=0.8)


def test_marketing_parser_rejects_fallback_and_oversized_output():
    with pytest.raises(ValueError):
        QwenAdapter._parse_marketing_output("Coffee product brief", 200)
    oversized = "a" * 201
    with pytest.raises(ValueError):
        QwenAdapter._parse_marketing_output(
            json.dumps({"generated_text": oversized, "confidence": 0.8}),
            200,
        )


@pytest.mark.asyncio
async def test_rewrite_handler_returns_marketing_shape(tmp_path):
    fake_adapter = Mock()
    fake_adapter.generate_marketing.return_value = MarketingGenerationResult(
        generated_text="Real marketing copy", confidence=0.9
    )
    ctx = HandlerContext(
        task_id=42,
        workspace=tmp_path / "task_42",
        storage=Mock(),
        models={"rewrite": fake_adapter},
        cancel_check=lambda: False,
    )

    result = await HANDLERS["rewrite"](
        ctx,
        {
            "mode": "marketing_generation",
            "template": "douyin_short_video",
            "max_length": 200,
            "product_name": "Coffee",
            "selling_points": "Low acid",
            "target_audience": "Office workers",
            "promotion": "Buy one get one",
            "persona_style": "Warm",
        },
    )

    fake_adapter.generate_marketing.assert_called_once()
    assert result == {"generated_text": "Real marketing copy", "confidence": 0.9}
    json.dumps(result)
