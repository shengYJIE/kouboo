from pathlib import Path

import pytest

from worker.capabilities.tts.schemas import SynthesisRequest, VoiceProfile
from worker.generation import (
    _caption_events,
    _content_chars,
    _expand_speech_configs,
    _expand_tts_segments,
    assert_tts_content_matches,
)


def _profile(path: Path, text: str = "固定参考文案") -> VoiceProfile:
    return VoiceProfile(
        voice_id="voice-1",
        reference_audio=path,
        reference_text=text,
        sample_rate=24_000,
    )


def test_cache_key_changes_when_reference_audio_changes(tmp_path):
    first = tmp_path / "first.wav"
    second = tmp_path / "second.wav"
    first.write_bytes(b"first-reference")
    second.write_bytes(b"second-reference")

    one = SynthesisRequest(text="目标文案", voice_profile=_profile(first))
    two = SynthesisRequest(text="目标文案", voice_profile=_profile(second))

    assert one.cache_key() != two.cache_key()


def test_cache_key_changes_when_reference_text_changes(tmp_path):
    reference = tmp_path / "reference.wav"
    reference.write_bytes(b"same-reference")

    one = SynthesisRequest(text="目标文案", voice_profile=_profile(reference, "参考一"))
    two = SynthesisRequest(text="目标文案", voice_profile=_profile(reference, "参考二"))

    assert one.cache_key() != two.cache_key()


def test_cache_key_changes_when_model_runtime_changes(tmp_path):
    reference = tmp_path / "reference.wav"
    reference.write_bytes(b"same-reference")

    one = SynthesisRequest(
        text="目标文案",
        voice_profile=_profile(reference),
        cache_namespace="model-a|runtime-1",
    )
    two = SynthesisRequest(
        text="目标文案",
        voice_profile=_profile(reference),
        cache_namespace="model-b|runtime-2",
    )

    assert one.cache_key() != two.cache_key()


def test_tts_content_gate_accepts_matching_chinese_text():
    assert_tts_content_matches(
        "八百标兵奔北坡，北坡炮兵并排跑。",
        "八百标兵奔北坡, 北坡炮兵并排跑",
        confidence=0.88,
    )


def test_tts_content_gate_accepts_matching_english_and_digits():
    assert_tts_content_matches(
        "Kouboo 2026 release candidate A",
        "kouboo, 2026 release candidate a.",
        confidence=0.91,
    )


def test_tts_content_gate_rejects_unrelated_output():
    with pytest.raises(RuntimeError, match="TTS content mismatch"):
        assert_tts_content_matches(
            "八百标兵奔北坡，北坡炮兵并排跑。",
            "you are a helpful assistant",
            confidence=0.0,
        )


def test_tts_content_gate_reports_metrics_for_empty_transcript():
    with pytest.raises(
        RuntimeError,
        match=r"TTS content mismatch: coverage=0\.000, confidence=0\.000",
    ):
        assert_tts_content_matches(
            "目标文案",
            "",
            confidence=0.0,
        )


def test_tts_segments_never_exceed_twenty_five_content_characters():
    text = "甲" * 408 + "。" + "乙" * 408 + "。"

    segments = _expand_tts_segments([text], ["neutral"])

    assert "".join(item.text for item in segments) == text
    assert all(len(_content_chars(item.text)) <= 25 for item in segments)
    assert len(segments) == 34
    assert {item.source_index for item in segments} == {0}
    assert segments[-1].is_source_end is True


def test_tts_segments_use_short_chunks_for_cosyvoice_stability():
    segments = _expand_tts_segments(["甲" * 60 + "。"], ["neutral"])

    assert [len(_content_chars(item.text)) for item in segments] == [25, 25, 10]
    assert "".join(item.text for item in segments) == "甲" * 60 + "。"


def test_tts_segments_merge_tiny_leading_clause_within_same_sentence():
    text = "大家好，今天想和大家分享一个观点，特别是对内向的朋友来说。"

    segments = _expand_tts_segments([text], ["neutral"])

    assert segments[0].text == "大家好，今天想和大家分享一个观点，"
    assert "".join(item.text for item in segments) == text


def test_tts_segments_preserve_source_emotion_and_boundaries():
    segments = _expand_tts_segments(
        ["甲" * 60 + "。", "第二句。"],
        ["happy", "neutral"],
    )

    assert [(item.source_index, item.emotion) for item in segments] == [
        (0, "happy"),
        (0, "happy"),
        (0, "happy"),
        (1, "neutral"),
    ]
    assert [item.is_source_end for item in segments] == [False, False, True, True]


def test_partial_speech_configs_leave_unconfigured_source_empty():
    segments = _expand_tts_segments(["第一句。", "第二句。"], ["neutral", "neutral"])

    configs = _expand_speech_configs(
        segments,
        [{"id": "0", "insert_asset_id": 12}],
    )

    assert configs[0]["insert_asset_id"] == 12
    assert configs[1] == {"id": "1", "text": "第二句。"}


def test_speech_configs_keep_positional_fallback_for_legacy_ids():
    segments = _expand_tts_segments(["第一句。", "第二句。"], ["neutral", "neutral"])

    configs = _expand_speech_configs(
        segments,
        [
            {"id": "persisted-1", "insert_asset_id": 12},
            {"id": "persisted-2", "overlay_asset_id": 13},
        ],
    )

    assert configs[0]["insert_asset_id"] == 12
    assert configs[1]["overlay_asset_id"] == 13


def test_default_caption_size_is_readable_for_portrait_video():
    events = _caption_events(["正常视频字幕"], [1000])

    assert events[0].font_size == 72
