"""
CosyVoice 语音合成适配器。

封装 CosyVoice 模型用于：
1. 零样本语音克隆（提供参考音频）
2. 按句生成（支持情绪和语速控制）
3. 智能缓存（相同句子/声音/情绪/版本复用）
"""

import hashlib
import logging
import re
from pathlib import Path
from typing import Optional

from .schemas import SynthesisRequest, SynthesisResult

logger = logging.getLogger(__name__)


class CosyVoiceAdapter:
    """
    CosyVoice 适配器（零样本语音克隆）。

    Attributes:
        model_name: 模型名称或路径
        cache_dir: 音频缓存目录
    """

    def __init__(
        self,
        model_name: str = "/models/Fun-CosyVoice3-0.5B-2512",
        cache_dir: Optional[Path] = None,
        device: str = "cuda",
        model=None,
    ):
        """
        初始化 CosyVoice 适配器。

        Args:
            model_name: 模型名称或路径
            cache_dir: 缓存目录（None 使用默认）
            device: 设备（"cuda" 或 "cpu"）
            model: 可选的预加载模型实例（用于测试注入）

        Raises:
            RuntimeError: 模型加载失败
        """

        self.model_name = model_name
        self.cache_dir = cache_dir or Path("./cache/tts")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.device = device
        self.cache_namespace = (
            f"{self.model_name}|transformers-4.51.3|tokenizers-0.21.4"
        )

        if model is not None:
            self.model = model
        else:
            try:
                # 延迟导入（避免测试时加载）
                logger.info(f"加载模型: {model_name}")
                self._load_model()
                logger.info(f"模型加载成功: {model_name}")

            except Exception as e:
                logger.error(f"模型加载失败: {e}")
                raise RuntimeError(f"无法加载模型 {model_name}: {e}") from e

    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        """
        合成语音。

        Args:
            request: 合成请求

        Returns:
            合成结果（包含音频路径和缓存信息）

        Raises:
            ValueError: 输入参数不合法
            RuntimeError: 合成失败
        """
        logger.info(
            f"开始合成: text='{request.text[:30]}...', "
            f"voice={request.voice_profile.voice_id}, "
            f"emotion={request.emotion}"
        )

        # 1. 检查缓存
        cross_lingual = len(re.findall(r"[A-Za-z]", request.text)) > len(
            re.findall(r"[\u4e00-\u9fff]", request.text)
        )
        request.cache_namespace = self.cache_namespace + (
            "|cross-lingual" if cross_lingual else ""
        )
        cache_key = request.cache_key()
        cached_path = self._get_cache_path(cache_key, request.voice_profile.voice_id)

        if cached_path.exists():
            logger.info(f"命中缓存: {cache_key}")
            duration, sample_rate = self._read_wav_metadata(cached_path)
            return SynthesisResult(
                audio_path=cached_path,
                duration=duration,
                sample_rate=sample_rate,
                cache_key=cache_key,
                from_cache=True,
            )

        # 2. 执行合成
        try:
            audio_path = self._generate_audio(
                request,
                cached_path,
                cross_lingual=cross_lingual,
            )
            duration, sample_rate = self._read_wav_metadata(audio_path)

            logger.info(
                f"合成完成: duration={duration:.2f}s, "
                f"cache_key={cache_key[:16]}..."
            )

            return SynthesisResult(
                audio_path=audio_path,
                duration=duration,
                sample_rate=sample_rate,
                cache_key=cache_key,
                from_cache=False,
            )

        except Exception as e:
            logger.error(f"合成失败: {e}")
            raise RuntimeError(f"语音合成失败: {e}") from e

    def _load_model(self):
        """
        加载 CosyVoice 模型。

        Raises:
            RuntimeError: 模型加载失败
        """
        try:
            from cosyvoice.cli.cosyvoice import AutoModel

            self.model = AutoModel(
                model_dir=str(self.model_name),
                load_trt=False,
                fp16=True,
            )

        except Exception as e:
            raise RuntimeError(f"模型加载失败: {e}") from e

    def _generate_audio(
        self,
        request: SynthesisRequest,
        output_path: Path,
        *,
        cross_lingual: bool,
    ) -> Path:
        """
        生成音频文件。

        Args:
            request: 合成请求
            output_path: 输出路径

        Returns:
            生成的音频文件路径

        Raises:
            RuntimeError: 生成失败
        """
        partial_path = output_path.with_suffix(".partial.wav")
        try:
            import torch

            # 构造 CosyVoice3 格式的 prompt
            prompt = f"You are a helpful assistant.<|endofprompt|>{request.voice_profile.reference_text}"

            def collect_audio(chunks):
                tensors = []
                for chunk in chunks:
                    if "tts_speech" not in chunk:
                        raise RuntimeError("模型返回的块缺少 'tts_speech' 字段")
                    tensors.append(chunk["tts_speech"])
                return tensors

            if cross_lingual:
                audio_tensors = collect_audio(
                    self.model.inference_cross_lingual(
                        f"You are a helpful assistant.<|endofprompt|>{request.text}",
                        str(request.voice_profile.reference_audio),
                        stream=False,
                        speed=request.speed,
                    )
                )
            else:
                try:
                    audio_tensors = collect_audio(
                        self.model.inference_zero_shot(
                            request.text,
                            prompt,
                            str(request.voice_profile.reference_audio),
                            stream=False,
                            speed=request.speed,
                        )
                    )
                except RuntimeError as error:
                    if "Kernel size can't be greater than actual input size" not in str(error):
                        raise
                    logger.warning(
                        "Zero-shot output was too short; retrying with cross-lingual cloning"
                    )
                    audio_tensors = collect_audio(
                        self.model.inference_cross_lingual(
                            f"You are a helpful assistant.<|endofprompt|>{request.text}",
                            str(request.voice_profile.reference_audio),
                            stream=False,
                            speed=request.speed,
                        )
                    )

            if not audio_tensors:
                raise RuntimeError("模型未生成任何音频块")

            # 拼接所有音频块
            speech = torch.cat(audio_tensors, dim=1)

            # 确保输出目录存在
            partial_path.parent.mkdir(parents=True, exist_ok=True)

            # 保存音频到临时文件
            self._save_wav(partial_path, speech, self.model.sample_rate)

            # 验证文件已创建且非空
            if not partial_path.exists():
                raise RuntimeError(f"音频文件未成功创建: {partial_path}")
            if partial_path.stat().st_size == 0:
                raise RuntimeError(f"音频文件为空: {partial_path}")

            # 原子性重命名
            partial_path.replace(output_path)

            return output_path

        except Exception as e:
            raise RuntimeError(f"音频生成失败: {e}") from e
        finally:
            # 清理临时文件
            partial_path.unlink(missing_ok=True)

    def _get_cache_path(self, cache_key: str, voice_id: str) -> Path:
        """
        获取缓存文件路径。

        Args:
            cache_key: 缓存键
            voice_id: 声音 ID

        Returns:
            缓存文件路径
        """
        # 使用 voice_id 的哈希值作为声音目录
        voice_hash = hashlib.sha256(voice_id.encode()).hexdigest()[:16]
        voice_dir = self.cache_dir / voice_hash

        # 使用缓存键前 2 位作为子目录（避免单目录文件过多）
        subdir = voice_dir / cache_key[:2]
        subdir.mkdir(parents=True, exist_ok=True)

        return subdir / f"{cache_key}.wav"

    def _save_wav(self, output_path: Path, speech, sample_rate: int):
        """
        使用 stdlib wave 保存 WAV 文件。

        Args:
            output_path: 输出路径
            speech: torch 音频张量
            sample_rate: 采样率

        Raises:
            RuntimeError: 保存失败
        """
        import wave

        import numpy as np

        # 将张量移到 CPU 并转为 numpy
        audio = speech.detach().cpu().numpy()

        # 处理维度：确保为 [channels, frames]
        if audio.ndim == 1:
            audio = audio[np.newaxis, :]
        elif audio.ndim != 2:
            raise RuntimeError(f"音频张量维度必须为 1-D 或 2-D，得到 {audio.ndim}-D")

        if audio.size == 0:
            raise RuntimeError("音频张量为空")

        channels, frames = audio.shape

        # 限幅并转换为 16-bit PCM
        audio = np.clip(audio, -1.0, 1.0)
        audio = (audio * 32767).astype(np.int16)

        # 交错通道：从 [channels, frames] 到 [frames, channels]
        audio = audio.T.copy(order="C")

        # 写入 WAV 文件
        with wave.open(str(output_path), "wb") as wav_file:
            wav_file.setnchannels(channels)
            wav_file.setsampwidth(2)
            wav_file.setframerate(sample_rate)
            wav_file.writeframes(audio.tobytes())

    def _read_wav_metadata(self, audio_path: Path) -> tuple[float, int]:
        """
        读取 WAV 文件的时长和采样率。

        Args:
            audio_path: 音频文件路径

        Returns:
            (时长（秒）, 采样率)

        Raises:
            RuntimeError: 无法读取音频
        """
        try:
            import wave

            with wave.open(str(audio_path), "rb") as wav_file:
                frames = wav_file.getnframes()
                rate = wav_file.getframerate()
                duration = frames / rate
                return duration, rate

        except Exception as e:
            raise RuntimeError(f"无法读取音频元数据: {e}") from e

    def _get_audio_duration(self, audio_path: Path) -> float:
        """
        获取音频时长。

        Args:
            audio_path: 音频文件路径

        Returns:
            时长（秒）

        Raises:
            RuntimeError: 无法读取音频
        """
        duration, _ = self._read_wav_metadata(audio_path)
        return duration

    def clear_cache(self, voice_id: Optional[str] = None):
        """
        清除缓存。

        Args:
            voice_id: 声音 ID（None 清除所有缓存）
        """
        if voice_id:
            logger.info(f"清除声音 {voice_id} 的缓存")
            voice_hash = hashlib.sha256(voice_id.encode()).hexdigest()[:16]
            voice_dir = self.cache_dir / voice_hash
            if voice_dir.exists():
                import shutil
                shutil.rmtree(voice_dir)
        else:
            logger.info("清除所有 TTS 缓存")
            import shutil

            if self.cache_dir.exists():
                shutil.rmtree(self.cache_dir)
                self.cache_dir.mkdir(parents=True, exist_ok=True)

    def get_cache_stats(self) -> dict:
        """
        获取缓存统计信息。

        Returns:
            {
                "total_files": int,
                "total_size_mb": float,
                "cache_dir": str,
            }
        """
        total_files = 0
        total_size = 0

        if self.cache_dir.exists():
            for file in self.cache_dir.rglob("*.wav"):
                total_files += 1
                total_size += file.stat().st_size

        return {
            "total_files": total_files,
            "total_size_mb": total_size / (1024 * 1024),
            "cache_dir": str(self.cache_dir),
        }
