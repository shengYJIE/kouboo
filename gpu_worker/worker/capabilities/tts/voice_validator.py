"""
声音样本验证器。

验证上传的声音样本是否符合 CosyVoice 克隆要求：
- 时长：10-30 秒
- 清晰度：无明显噪音和削波
- 单人声：无背景人声
- 无背景音乐
"""

import logging
from pathlib import Path
from typing import Optional

import numpy as np

from .schemas import AudioQuality, VoiceValidationResult

logger = logging.getLogger(__name__)


class VoiceValidator:
    """
    声音样本验证器。

    验证规则：
    1. 时长：10-30 秒（过短无法捕捉特征，过长影响推理效率）
    2. 格式：支持 wav/mp3/flac/m4a
    3. 采样率：建议 16kHz 或以上
    4. 削波检测：振幅 > 0.95 的样本占比 < 1%
    5. 静音检测：连续静音 > 2s 视为质量问题
    6. 噪音检测：基于能量分布的简单估计
    7. 多人声检测：基于能量方差的启发式方法
    """

    # 验证阈值
    MIN_DURATION = 10.0  # 最短时长（秒）
    MAX_DURATION = 30.0  # 最长时长（秒）
    MIN_SAMPLE_RATE = 16000  # 最低采样率（Hz）
    CLIPPING_THRESHOLD = 0.95  # 削波阈值（振幅）
    CLIPPING_RATIO_LIMIT = 0.01  # 削波样本占比上限（1%）
    SILENCE_THRESHOLD = 0.01  # 静音阈值（振幅）
    SILENCE_DURATION_LIMIT = 2.0  # 连续静音时长上限（秒）
    MIN_SNR_DB = 15.0  # 最低信噪比（dB）

    def validate(self, audio_path: Path) -> VoiceValidationResult:
        """
        验证声音样本。

        Args:
            audio_path: 音频文件路径

        Returns:
            验证结果
        """
        logger.info("开始验证声音样本")

        try:
            # 1. 加载音频
            audio, sample_rate = self._load_audio(audio_path)

            # librosa mono=False 返回 (channels, samples) 格式
            if audio.ndim == 1:
                channels = 1
                num_samples = len(audio)
            else:
                channels = audio.shape[0]  # librosa: (channels, samples)
                num_samples = audio.shape[1]

            duration = num_samples / sample_rate

            logger.debug(
                f"音频信息: duration={duration:.2f}s, "
                f"sample_rate={sample_rate}Hz, channels={channels}"
            )

            # 转为单声道（如果是立体声）
            if audio.ndim > 1:
                audio = np.mean(audio, axis=0)  # 在声道维度取平均

            # 2. 时长检查
            if duration < self.MIN_DURATION:
                return VoiceValidationResult(
                    valid=False,
                    quality=AudioQuality.REJECTED,
                    duration=duration,
                    sample_rate=sample_rate,
                    channels=channels,
                    has_clipping=False,
                    has_noise=False,
                    has_silence=False,
                    has_multiple_speakers=False,
                    error_message=f"音频时长 {duration:.1f}s 过短（最少 {self.MIN_DURATION}s）",
                    suggestions=["请提供至少 10 秒的清晰语音样本"],
                )

            if duration > self.MAX_DURATION:
                return VoiceValidationResult(
                    valid=False,
                    quality=AudioQuality.REJECTED,
                    duration=duration,
                    sample_rate=sample_rate,
                    channels=channels,
                    has_clipping=False,
                    has_noise=False,
                    has_silence=False,
                    has_multiple_speakers=False,
                    error_message=f"音频时长 {duration:.1f}s 过长（最多 {self.MAX_DURATION}s）",
                    suggestions=["请裁剪音频到 30 秒以内"],
                )

            # 3. 采样率检查
            if sample_rate < self.MIN_SAMPLE_RATE:
                logger.warning(
                    f"采样率 {sample_rate}Hz 低于推荐值 {self.MIN_SAMPLE_RATE}Hz"
                )

            # 4. 削波检测
            has_clipping, clipping_ratio = self._detect_clipping(audio)

            # 5. 静音检测
            has_silence, max_silence_duration = self._detect_silence(
                audio, sample_rate
            )

            # 6. 噪音检测（信噪比）
            has_noise, snr_db = self._detect_noise(audio)

            # 7. 多人声检测（简单启发式）
            has_multiple_speakers = self._detect_multiple_speakers(audio)

            # 8. 综合评估质量
            quality, valid, error_message, suggestions = self._assess_quality(
                duration=duration,
                sample_rate=sample_rate,
                has_clipping=has_clipping,
                clipping_ratio=clipping_ratio,
                has_silence=has_silence,
                max_silence_duration=max_silence_duration,
                has_noise=has_noise,
                snr_db=snr_db,
                has_multiple_speakers=has_multiple_speakers,
            )

            result = VoiceValidationResult(
                valid=valid,
                quality=quality,
                duration=duration,
                sample_rate=sample_rate,
                channels=channels,
                has_clipping=has_clipping,
                has_noise=has_noise,
                has_silence=has_silence,
                has_multiple_speakers=has_multiple_speakers,
                snr_db=snr_db,
                error_message=error_message,
                suggestions=suggestions,
            )

            logger.info(
                f"验证完成: valid={valid}, quality={quality.value}, "
                f"snr={snr_db:.1f}dB" if snr_db else f"验证完成: valid={valid}, quality={quality.value}"
            )
            return result

        except Exception as e:
            logger.error("声音样本验证失败: %s", type(e).__name__)
            return VoiceValidationResult(
                valid=False,
                quality=AudioQuality.REJECTED,
                duration=0.0,
                sample_rate=0,
                channels=0,
                has_clipping=False,
                has_noise=False,
                has_silence=False,
                has_multiple_speakers=False,
                error_message=f"无法读取音频文件: {e}",
                suggestions=["请确保文件格式正确（支持 wav/mp3/flac/m4a）"],
            )

    def _load_audio(self, audio_path: Path) -> tuple[np.ndarray, int]:
        """
        加载音频文件。

        Args:
            audio_path: 音频文件路径

        Returns:
            (audio_array, sample_rate)

        Raises:
            RuntimeError: 音频加载失败
        """
        try:
            import librosa

            # 加载音频（保持原始采样率）
            audio, sample_rate = librosa.load(audio_path, sr=None, mono=False)
            return audio, sample_rate

        except Exception as e:
            raise RuntimeError(f"无法加载音频: {e}") from e

    def _detect_clipping(self, audio: np.ndarray) -> tuple[bool, float]:
        """
        检测削波失真。

        Args:
            audio: 音频数组

        Returns:
            (has_clipping, clipping_ratio)
        """
        # 计算接近削波的样本比例
        clipped_samples = np.abs(audio) > self.CLIPPING_THRESHOLD
        clipping_ratio = float(np.mean(clipped_samples))

        has_clipping = bool(clipping_ratio > self.CLIPPING_RATIO_LIMIT)

        logger.debug(f"削波检测: ratio={clipping_ratio:.4f}, has_clipping={has_clipping}")
        return has_clipping, clipping_ratio

    def _detect_silence(
        self, audio: np.ndarray, sample_rate: int
    ) -> tuple[bool, float]:
        """
        检测过长静音。

        Args:
            audio: 音频数组
            sample_rate: 采样率

        Returns:
            (has_silence, max_silence_duration)
        """
        # 计算能量
        energy = np.abs(audio)

        # 标记静音帧
        is_silence = energy < self.SILENCE_THRESHOLD

        # 找到最长的连续静音段
        max_silence_samples = 0
        current_silence_samples = 0

        for silent in is_silence:
            if silent:
                current_silence_samples += 1
                max_silence_samples = max(max_silence_samples, current_silence_samples)
            else:
                current_silence_samples = 0

        max_silence_duration = max_silence_samples / sample_rate
        has_silence = bool(max_silence_duration > self.SILENCE_DURATION_LIMIT)

        logger.debug(
            f"静音检测: max_silence={max_silence_duration:.2f}s, "
            f"has_silence={has_silence}"
        )
        return has_silence, max_silence_duration

    def _detect_noise(self, audio: np.ndarray) -> tuple[bool, Optional[float]]:
        """
        检测背景噪音（基于信噪比估计）。

        使用频谱噪声基底估计器区分谐波语音和宽带噪声。
        对每帧进行 Hann 加窗和 FFT，通过中位数功率估计宽带噪声，
        计算信号/噪声功率比，最后取帧间中位数。

        Args:
            audio: 音频数组

        Returns:
            (has_noise, snr_db)
        """
        try:
            # 处理边界情况
            if len(audio) < 2:
                return False, None

            # 检查静音
            total_power = float(np.mean(audio**2))
            if total_power == 0:
                return False, None

            # 帧参数（固定小尺寸）
            frame_size = 2048
            hop_size = 1024

            # 对短音频缩短帧大小
            if len(audio) < frame_size:
                frame_size = max(512, len(audio) // 2)
                hop_size = frame_size // 2

            if frame_size < 2:
                return False, None

            # Hann 窗
            window = np.hanning(frame_size)

            # 帧级 SNR 列表
            frame_snrs = []

            # 处理每一帧
            for start in range(0, len(audio) - frame_size + 1, hop_size):
                frame = audio[start : start + frame_size]

                # 加窗
                windowed = frame * window

                # FFT 和单边功率谱
                fft = np.fft.rfft(windowed)
                power_spectrum = np.abs(fft) ** 2

                # 跳过静音帧
                frame_total_power = float(np.sum(power_spectrum))
                if frame_total_power == 0:
                    continue

                # 估计宽带噪声基底：中位数功率
                # 对于指数分布（纯噪声的周期图），median = noise_level * log(2)
                median_power = float(np.median(power_spectrum))
                if median_power == 0:
                    continue

                # 恢复噪声水平
                noise_level = median_power / np.log(2)

                # 总噪声功率 = 噪声水平 * bin 数
                n_bins = len(power_spectrum)
                total_noise_power = noise_level * n_bins

                # 信号功率 = 总功率 - 总噪声功率
                signal_power_frame = frame_total_power - total_noise_power

                # 防止负值或零
                if signal_power_frame <= 0 or total_noise_power <= 0:
                    continue

                # 帧 SNR (dB)
                snr_frame = 10 * np.log10(signal_power_frame / total_noise_power)
                frame_snrs.append(float(snr_frame))

            # 如果没有有效帧
            if len(frame_snrs) == 0:
                return False, None

            # 聚合：中位数 SNR
            snr_db = float(np.median(frame_snrs))

            has_noise = bool(snr_db < self.MIN_SNR_DB)

            logger.debug(f"噪音检测: snr={snr_db:.1f}dB, has_noise={has_noise}")
            return has_noise, snr_db

        except Exception as e:
            logger.warning("SNR 计算失败: %s", type(e).__name__)
            return False, None

    def _detect_multiple_speakers(self, audio: np.ndarray) -> bool:
        """
        检测多人声（简单启发式方法）。

        基于能量方差：多人声通常表现为能量分布的高方差。

        Args:
            audio: 音频数组

        Returns:
            True 如果检测到多人声
        """
        try:
            # 计算短时能量
            frame_length = 2048
            hop_length = 512

            frames: list[float] = []
            for i in range(0, len(audio) - frame_length, hop_length):
                frame = audio[i : i + frame_length]
                energy = np.sum(frame**2)
                frames.append(energy)

            frame_energies = np.array(frames)

            # 计算能量方差
            if len(frame_energies) > 0:
                energy_std = np.std(frame_energies)
                energy_mean = np.mean(frame_energies)

                if energy_mean > 0:
                    coefficient_of_variation = energy_std / energy_mean

                    # 高变异系数可能表示多人声（阈值需要实验调整）
                    has_multiple = bool(coefficient_of_variation > 2.0)

                    logger.debug(
                        f"多人声检测: cv={coefficient_of_variation:.2f}, "
                        f"has_multiple={has_multiple}"
                    )
                    return has_multiple

            return False

        except Exception as e:
            logger.warning("多人声检测失败: %s", type(e).__name__)
            return False

    def _assess_quality(
        self,
        duration: float,
        sample_rate: int,
        has_clipping: bool,
        clipping_ratio: float,
        has_silence: bool,
        max_silence_duration: float,
        has_noise: bool,
        snr_db: Optional[float],
        has_multiple_speakers: bool,
    ) -> tuple[AudioQuality, bool, Optional[str], list[str]]:
        """
        综合评估音频质量。

        Returns:
            (quality, valid, error_message, suggestions)
        """
        suggestions = []

        # 严重问题（直接拒绝）
        if has_multiple_speakers:
            return (
                AudioQuality.REJECTED,
                False,
                "检测到多人声，请提供单人语音样本",
                ["使用单人清晰语音录制", "避免背景对话或电视声音"],
            )

        if has_clipping:
            suggestions.append(
                f"检测到削波失真（{clipping_ratio*100:.1f}% 样本），请降低录音音量"
            )

        if has_silence:
            suggestions.append(
                f"检测到过长静音（{max_silence_duration:.1f}s），请裁剪静音部分"
            )

        if has_noise and snr_db is not None:
            suggestions.append(
                f"背景噪音较明显（SNR {snr_db:.1f}dB），建议在安静环境录制"
            )

        if sample_rate < self.MIN_SAMPLE_RATE:
            suggestions.append(
                f"采样率 {sample_rate}Hz 较低，建议使用 {self.MIN_SAMPLE_RATE}Hz 或以上"
            )

        # 质量评估
        if has_clipping or has_silence:
            return (
                AudioQuality.POOR,
                False,
                "音频质量较差，请改进后重新上传",
                suggestions,
            )

        if has_noise:
            return (
                AudioQuality.GOOD,
                True,
                None,
                suggestions or ["音频可用，但建议在更安静的环境录制以获得更好效果"],
            )

        return (
            AudioQuality.EXCELLENT,
            True,
            None,
            suggestions or ["音频质量优秀"],
        )
