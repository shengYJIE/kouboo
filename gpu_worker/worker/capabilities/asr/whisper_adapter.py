"""
Whisper 转写适配器

封装 openai-whisper 或 faster-whisper，提供统一的转写接口。
"""

from pathlib import Path
from typing import List, Optional
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class Word:
    """词级时间戳"""
    word: str
    start: float
    end: float
    probability: float = 0.0


@dataclass
class Segment:
    """转写片段"""
    id: int
    text: str
    start: float
    end: float
    words: List[Word]
    avg_logprob: float = 0.0


@dataclass
class TranscriptionResult:
    """转写结果"""
    text: str
    language: str
    segments: List[Segment]
    duration: float
    confidence: float


class WhisperAdapter:
    """Whisper 模型适配器"""

    VALID_MODEL_SIZES = [
        "tiny", "base", "small", "medium", "large",
        "large-v2", "large-v3", "turbo"
    ]

    def __init__(
        self,
        model_size: str = "base",
        device: str = "cuda",
        model=None,
        model_path: Path | str | None = None,
    ):
        """
        初始化 Whisper 适配器

        Args:
            model_size: 模型大小（tiny/base/small/medium/large/large-v3/turbo）
            device: 设备（cuda/cpu）
            model: 可选的预加载模型（用于测试注入）
        """
        if model_size not in self.VALID_MODEL_SIZES:
            raise ValueError(f"不支持的模型大小: {model_size}。支持: {self.VALID_MODEL_SIZES}")

        self.model_size = model_size
        self.device = device
        self.model = model
        self.model_path = Path(model_path) if model_path else None

    def _load_model(self):
        """加载 Whisper 模型（惰性加载）"""
        if self.model is not None:
            return
        try:
            import whisper
            logger.info(f"加载 Whisper 模型: {self.model_size}")
            source = str(self.model_path) if self.model_path else self.model_size
            self.model = whisper.load_model(source, device=self.device)
            logger.info("Whisper 模型加载成功")
        except ImportError:
            raise RuntimeError(
                "whisper 未安装。请运行: pip install openai-whisper"
            )
        except Exception as e:
            raise RuntimeError(f"Whisper 模型加载失败: {e}")

    def transcribe(
        self,
        audio_path: Path,
        language: Optional[str] = None,
        word_timestamps: bool = True,
        initial_prompt: Optional[str] = None,
    ) -> TranscriptionResult:
        """
        转写音频文件

        Args:
            audio_path: 音频文件路径
            language: 指定语言（None 则自动检测）
            word_timestamps: 是否返回词级时间戳
            initial_prompt: 初始提示词（用于提高准确率）

        Returns:
            TranscriptionResult: 转写结果

        Raises:
            ValueError: 未检测到语音
            RuntimeError: 音频解码失败或转写失败
        """
        if not audio_path.exists():
            raise FileNotFoundError(f"音频文件不存在: {audio_path}")

        # 惰性加载模型
        self._load_model()

        try:
            # 转写音频
            result = self.model.transcribe(
                str(audio_path),
                language=language,
                word_timestamps=word_timestamps,
                initial_prompt=initial_prompt,
                verbose=False,
            )

            # 检查是否检测到语音
            if not result.get("text") or not result["text"].strip():
                raise ValueError("未检测到语音")

            # 提取语言
            detected_language = result.get("language", "zh")

            # 构建片段
            segments = []
            for i, seg in enumerate(result.get("segments", [])):
                words = []
                if word_timestamps and "words" in seg:
                    words = [
                        Word(
                            word=w.get("word", "").strip(),
                            start=w.get("start", 0.0),
                            end=w.get("end", 0.0),
                            probability=w.get("probability", 0.0),
                        )
                        for w in seg["words"]
                    ]

                segments.append(
                    Segment(
                        id=i,
                        text=seg.get("text", "").strip(),
                        start=seg.get("start", 0.0),
                        end=seg.get("end", 0.0),
                        words=words,
                        avg_logprob=seg.get("avg_logprob", 0.0),
                    )
                )

            # 计算整体置信度（基于平均对数概率）
            if segments:
                avg_logprob = sum(s.avg_logprob for s in segments) / len(segments)
                # 将对数概率转换为 0-1 的置信度
                # avg_logprob 通常在 -1 到 0 之间
                confidence = max(0.0, min(1.0, 1.0 + avg_logprob))
            else:
                confidence = 0.0

            # 计算音频时长
            duration = segments[-1].end if segments else 0.0

            return TranscriptionResult(
                text=result["text"].strip(),
                language=detected_language,
                segments=segments,
                duration=duration,
                confidence=confidence,
            )

        except ValueError:
            # 重新抛出无语音错误
            raise
        except Exception as e:
            error_msg = str(e).lower()
            if "decode" in error_msg or "load" in error_msg or "format" in error_msg:
                raise RuntimeError(f"音频解码失败: {e}")
            else:
                raise RuntimeError(f"转写失败: {e}")

    def transcribe_batch(
        self,
        audio_paths: List[Path],
        language: Optional[str] = None,
        word_timestamps: bool = True,
    ) -> List[Optional[TranscriptionResult]]:
        """
        批量转写音频文件

        Args:
            audio_paths: 音频文件路径列表
            language: 指定语言（None 则自动检测）
            word_timestamps: 是否返回词级时间戳

        Returns:
            List[TranscriptionResult]: 转写结果列表
        """
        results: List[Optional[TranscriptionResult]] = []
        for audio_path in audio_paths:
            try:
                result = self.transcribe(
                    audio_path,
                    language=language,
                    word_timestamps=word_timestamps,
                )
                results.append(result)
            except Exception as e:
                logger.error(f"转写失败 {audio_path}: {e}")
                # 继续处理其他文件
                results.append(None)

        return results
