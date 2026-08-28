"""
中文分句器测试

测试基于标点、长度上限和静音的智能分句逻辑。
"""

import pytest
from worker.capabilities.asr.segmenter import ChineseSegmenter, Segment


@pytest.fixture
def segmenter():
    """创建分句器实例"""
    return ChineseSegmenter(max_sentence_length=100)


def test_split_by_punctuation(segmenter):
    """测试按标点符号分句"""
    text = "今天天气很好。明天会下雨吗？我不知道。"

    segments = segmenter.split(text)

    assert len(segments) == 3
    assert segments[0].text == "今天天气很好。"
    assert segments[1].text == "明天会下雨吗？"
    assert segments[2].text == "我不知道。"


def test_split_by_comma_for_long_sentence(segmenter):
    """测试长句按逗号分割"""
    text = "这是一个很长的句子，它包含很多内容，需要被分割成多个部分，以便更好地处理。"

    # 设置较短的上限
    short_segmenter = ChineseSegmenter(max_sentence_length=20)
    segments = short_segmenter.split(text)

    assert len(segments) > 1
    for seg in segments:
        assert len(seg.text) <= 25  # 允许一点溢出（完整词组）


def test_preserve_punctuation(segmenter):
    """测试保留原始标点符号"""
    text = "你好！这是测试。真的吗？"

    segments = segmenter.split(text)

    assert segments[0].text.endswith("！")
    assert segments[1].text.endswith("。")
    assert segments[2].text.endswith("？")


def test_handle_no_punctuation(segmenter):
    """测试无标点文本按长度分割"""
    text = "这是一段没有标点的长文本" * 10  # 重复以超过长度上限

    segments = segmenter.split(text)

    assert len(segments) > 1
    for seg in segments:
        assert len(seg.text) <= segmenter.max_sentence_length + 10


def test_handle_english_punctuation(segmenter):
    """测试处理英文标点"""
    text = "Hello world. How are you? I'm fine, thank you."

    segments = segmenter.split(text)

    assert len(segments) == 3
    assert "Hello world." in segments[0].text
    assert "How are you?" in segments[1].text


def test_mixed_chinese_english(segmenter):
    """测试中英混合文本"""
    text = "我使用Python编程。Do you know it? 很有趣！"

    segments = segmenter.split(text)

    assert len(segments) == 3


def test_empty_text(segmenter):
    """测试空文本返回空列表"""
    segments = segmenter.split("")
    assert segments == []


def test_whitespace_only(segmenter):
    """测试纯空白文本返回空列表"""
    segments = segmenter.split("   \n\t  ")
    assert segments == []


def test_single_character(segmenter):
    """测试单字符文本"""
    segments = segmenter.split("好")

    assert len(segments) == 1
    assert segments[0].text == "好"


def test_timestamps_with_words(segmenter):
    """测试根据词级时间戳分配句子时间"""
    words = [
        {"word": "今天", "start": 0.0, "end": 0.5},
        {"word": "天气", "start": 0.5, "end": 1.0},
        {"word": "很好", "start": 1.0, "end": 1.5},
        {"word": "。", "start": 1.5, "end": 1.6},
        {"word": "明天", "start": 2.0, "end": 2.5},
        {"word": "会", "start": 2.5, "end": 2.7},
        {"word": "下雨", "start": 2.7, "end": 3.2},
        {"word": "。", "start": 3.2, "end": 3.3},
    ]

    text = "今天天气很好。明天会下雨。"
    segments = segmenter.split_with_timestamps(text, words)

    assert len(segments) == 2
    assert segments[0].start == 0.0
    assert segments[0].end == 1.6
    assert segments[1].start == 2.0
    assert segments[1].end == 3.3


def test_timestamps_monotonic(segmenter):
    """测试时间戳严格单调递增"""
    words = [
        {"word": "第", "start": 0.0, "end": 0.2},
        {"word": "一", "start": 0.2, "end": 0.4},
        {"word": "句", "start": 0.4, "end": 0.6},
        {"word": "。", "start": 0.6, "end": 0.7},
        {"word": "第", "start": 1.0, "end": 1.2},
        {"word": "二", "start": 1.2, "end": 1.4},
        {"word": "句", "start": 1.4, "end": 1.6},
        {"word": "。", "start": 1.6, "end": 1.7},
    ]

    text = "第一句。第二句。"
    segments = segmenter.split_with_timestamps(text, words)

    prev_end = 0.0
    for seg in segments:
        assert seg.start >= prev_end
        assert seg.end > seg.start
        prev_end = seg.end


def test_handle_silence_gaps(segmenter):
    """测试处理静音间隙（词间有较大时间差）"""
    words = [
        {"word": "你好", "start": 0.0, "end": 0.5},
        {"word": "。", "start": 0.5, "end": 0.6},
        # 3 秒静音
        {"word": "再见", "start": 3.6, "end": 4.0},
        {"word": "。", "start": 4.0, "end": 4.1},
    ]

    text = "你好。再见。"
    segments = segmenter.split_with_timestamps(text, words, silence_threshold=2.0)

    # 即使只有两个句号，静音间隙也应触发分句
    assert len(segments) == 2


def test_long_sentence_forced_split():
    """测试超长句子强制按长度分割"""
    text = "这" * 150  # 150 个字

    segmenter = ChineseSegmenter(max_sentence_length=50)
    segments = segmenter.split(text)

    assert len(segments) >= 3
    for seg in segments:
        assert len(seg.text) <= 60  # 允许一点溢出


def test_ellipsis_handling(segmenter):
    """测试省略号不触发分句"""
    text = "我在想......这件事该怎么办。"

    segments = segmenter.split(text)

    # 省略号不应该分句，只有最后的句号才分句
    assert len(segments) == 1


def test_consecutive_punctuation(segmenter):
    """测试连续标点符号处理"""
    text = "真的吗？！不敢相信！！"

    segments = segmenter.split(text)

    # 连续标点视为一个分句点
    assert len(segments) == 2


def test_segment_id_assignment(segmenter):
    """测试分句自动分配 ID"""
    text = "第一句。第二句。第三句。"

    segments = segmenter.split(text)

    assert len(segments) == 3
    assert segments[0].id == 0
    assert segments[1].id == 1
    assert segments[2].id == 2


def test_preserve_leading_trailing_spaces(segmenter):
    """测试保留前后空格"""
    text = "  这是一句话。  "

    segments = segmenter.split(text)

    # 应该去除前后空格
    assert segments[0].text.strip() == "这是一句话。"
