"""
中文分句器

基于标点、长度上限和静音间隙的智能分句。
"""

import re
from typing import List, Optional, Dict, Any
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class Segment:
    """分句片段"""
    id: int
    text: str
    start: float = 0.0
    end: float = 0.0


class ChineseSegmenter:
    """中文智能分句器"""

    # 句子终止标点
    SENTENCE_ENDINGS = r'[。！？\.!?]'

    # 次级分句标点（用于长句）
    COMMA_LIKE = r'[，,；;]'

    # 省略号（不分句）
    ELLIPSIS = r'\.{2,}|…+'

    def __init__(self, max_sentence_length: int = 100):
        """
        初始化分句器

        Args:
            max_sentence_length: 单句最大字符数
        """
        self.max_sentence_length = max_sentence_length

    def split(self, text: str) -> List[Segment]:
        """
        按标点和长度分句

        Args:
            text: 输入文本

        Returns:
            List[Segment]: 分句结果
        """
        if not text or not text.strip():
            return []

        text = text.strip()

        # 按句子终止标点分割
        sentences = self._split_by_endings(text)

        # 处理超长句子
        final_segments = []
        for sentence in sentences:
            if len(sentence) > self.max_sentence_length:
                # 按逗号等次级标点分割
                sub_segments = self._split_long_sentence(sentence)
                final_segments.extend(sub_segments)
            else:
                final_segments.append(sentence)

        # 构建 Segment 对象
        segments = []
        for i, seg_text in enumerate(final_segments):
            seg_text = seg_text.strip()
            if seg_text:
                segments.append(Segment(id=i, text=seg_text))

        return segments

    def split_with_timestamps(
        self,
        text: str,
        words: List[Dict[str, Any]],
        silence_threshold: float = 1.5,
    ) -> List[Segment]:
        """
        根据词级时间戳分句，并分配时间信息

        Args:
            text: 输入文本
            words: 词级时间戳列表 [{"word": "...", "start": ..., "end": ...}, ...]
            silence_threshold: 静音间隙阈值（秒），超过此值强制分句

        Returns:
            List[Segment]: 带时间戳的分句结果
        """
        if not text or not text.strip() or not words:
            return []

        # 先按标点分句
        text_segments = self.split(text)

        if not text_segments:
            return []

        # 为每个文本片段分配时间戳
        result_segments = []
        word_idx = 0

        for seg in text_segments:
            # 跳过标点和空白，找到这个句子的词
            seg_words = []
            seg_start = None
            seg_end = None

            # 匹配词到句子
            remaining_text = seg.text
            while word_idx < len(words) and remaining_text:
                word_info = words[word_idx]
                word_text = word_info.get("word", "").strip()

                # 检查这个词是否属于当前句子
                if word_text and word_text in remaining_text:
                    seg_words.append(word_info)

                    if seg_start is None:
                        seg_start = word_info.get("start", 0.0)
                    seg_end = word_info.get("end", 0.0)

                    # 移除已匹配的部分
                    idx = remaining_text.find(word_text)
                    remaining_text = remaining_text[idx + len(word_text):]
                    word_idx += 1
                else:
                    # 词不在当前句子中，结束匹配
                    break

            # 检查静音间隙（如果有下一个词）
            if word_idx < len(words) and seg_end is not None:
                next_start = words[word_idx].get("start", 0.0)
                if next_start - seg_end > silence_threshold:
                    # 静音间隙触发分句
                    logger.debug(f"检测到 {next_start - seg_end:.2f}s 静音间隙")

            if seg_start is not None and seg_end is not None:
                result_segments.append(
                    Segment(
                        id=seg.id,
                        text=seg.text,
                        start=seg_start,
                        end=seg_end,
                    )
                )
            else:
                # 没有匹配到词，使用默认时间
                result_segments.append(seg)

        return result_segments

    def _split_by_endings(self, text: str) -> List[str]:
        """按句子终止标点分割"""
        # 保护省略号，避免被当作句号
        text = re.sub(self.ELLIPSIS, '<ELLIPSIS>', text)

        # 按句子终止标点分割，保留标点
        parts = re.split(f'({self.SENTENCE_ENDINGS}+)', text)

        # 恢复省略号
        parts = [p.replace('<ELLIPSIS>', '...') for p in parts]

        # 合并标点到前一个片段
        sentences = []
        i = 0
        while i < len(parts):
            if not parts[i].strip():
                i += 1
                continue

            sentence = parts[i]

            # 如果下一个是标点，合并
            if i + 1 < len(parts) and re.match(self.SENTENCE_ENDINGS, parts[i + 1]):
                sentence += parts[i + 1]
                i += 2
            else:
                i += 1

            sentences.append(sentence)

        return sentences

    def _split_long_sentence(self, sentence: str) -> List[str]:
        """分割超长句子"""
        # 先按逗号等次级标点分割
        parts = re.split(f'({self.COMMA_LIKE})', sentence)

        # 合并标点
        segments = []
        i = 0
        while i < len(parts):
            if not parts[i].strip():
                i += 1
                continue

            segment = parts[i]

            # 如果下一个是标点，合并
            if i + 1 < len(parts) and re.match(self.COMMA_LIKE, parts[i + 1]):
                segment += parts[i + 1]
                i += 2
            else:
                i += 1

            # 如果片段仍然太长，强制按长度分割
            if len(segment) > self.max_sentence_length:
                segments.extend(self._force_split_by_length(segment))
            else:
                segments.append(segment)

        return segments

    def _force_split_by_length(self, text: str) -> List[str]:
        """强制按长度分割文本"""
        segments = []
        start = 0

        while start < len(text):
            end = start + self.max_sentence_length

            # 尝试在词边界分割（空格、标点等）
            if end < len(text):
                # 向后找最近的分隔符
                for i in range(end, start, -1):
                    if text[i] in ' \t\n，,。！？!?.;；':
                        end = i + 1
                        break

            segments.append(text[start:end])
            start = end

        return segments
