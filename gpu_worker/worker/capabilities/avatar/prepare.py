"""
人物视频预处理器。

功能：
- 音轨移除
- 帧率标准化
- 分辨率标准化
- 循环边界检测
- 结果缓存
"""

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple

import numpy as np

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

from worker.capabilities.avatar.schemas import (
    PreprocessConfig,
    PreprocessResult,
)

logger = logging.getLogger(__name__)


class VideoPreprocessor:
    """人物视频预处理器"""

    def __init__(self, cache_dir: Path):
        """
        初始化预处理器。

        Args:
            cache_dir: 缓存目录
        """
        if not CV2_AVAILABLE:
            raise ImportError("opencv-python 未安装，无法使用视频预处理功能")

        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def preprocess(
        self,
        video_path: Path,
        config: PreprocessConfig,
        cache_key: Optional[str] = None,
    ) -> PreprocessResult:
        """
        预处理视频。

        Args:
            video_path: 输入视频路径
            config: 预处理配置
            cache_key: 缓存键（用于查找缓存）

        Returns:
            预处理结果
        """
        # 检查视频是否存在
        if not video_path.exists():
            return PreprocessResult(
                success=False,
                output_path=Path(""),
                original_fps=0.0,
                target_fps=config.target_fps,
                fps_changed=False,
                audio_removed=False,
                resolution_changed=False,
                error_message=f"视频文件不存在: {video_path}",
            )

        # 检查缓存
        if cache_key:
            cached_path = self._get_cache_path(cache_key)
            if cached_path.exists():
                logger.info(f"命中预处理缓存: {cache_key}")
                # 读取原始 fps
                try:
                    cap = cv2.VideoCapture(str(video_path))
                    original_fps = cap.get(cv2.CAP_PROP_FPS)
                    cap.release()
                except Exception:
                    original_fps = config.target_fps

                return PreprocessResult(
                    success=True,
                    output_path=cached_path,
                    original_fps=original_fps,
                    target_fps=config.target_fps,
                    fps_changed=abs(original_fps - config.target_fps) > 0.1,
                    audio_removed=config.remove_audio,
                    resolution_changed=config.normalize_resolution,
                )

        # 提取视频信息
        try:
            cap = cv2.VideoCapture(str(video_path))
            if not cap.isOpened():
                return self._create_error_result(config, "无法打开视频文件")

            original_fps = cap.get(cv2.CAP_PROP_FPS)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            cap.release()

        except Exception as e:
            return self._create_error_result(config, f"读取视频信息失败: {e}")

        # 确定输出路径
        if cache_key:
            output_path = self._get_cache_path(cache_key)
        else:
            output_path = self.cache_dir / f"preprocessed_{video_path.name}"

        output_path.parent.mkdir(parents=True, exist_ok=True)

        # 判断是否需要处理
        fps_changed = abs(original_fps - config.target_fps) > 0.1
        resolution_changed = config.normalize_resolution and (
            (config.target_width and width != config.target_width) or
            (config.target_height and height != config.target_height)
        )

        needs_processing = (
            fps_changed or
            config.remove_audio or
            resolution_changed or
            config.detect_loop_boundary
        )

        if not needs_processing:
            # 无需处理，直接复制
            shutil.copy(video_path, output_path)
            return PreprocessResult(
                success=True,
                output_path=output_path,
                original_fps=original_fps,
                target_fps=config.target_fps,
                fps_changed=False,
                audio_removed=False,
                resolution_changed=False,
            )

        ping_pong = False
        if config.detect_loop_boundary:
            loop_start, loop_end = self._detect_loop_boundary(video_path)
            ping_pong = loop_start is None or loop_end is None

        # 执行预处理
        try:
            # 使用 ffmpeg 进行处理
            success, error = self._process_with_ffmpeg(
                video_path,
                output_path,
                config,
                original_fps,
                width,
                height,
                total_frames,
                ping_pong,
            )

            if not success:
                return self._create_error_result(config, error or "FFmpeg processing failed")

            # 循环边界检测
            loop_start_frame = None
            loop_end_frame = None
            if config.detect_loop_boundary:
                loop_start_frame, loop_end_frame = self._detect_loop_boundary(output_path)

            return PreprocessResult(
                success=True,
                output_path=output_path,
                original_fps=original_fps,
                target_fps=config.target_fps,
                fps_changed=fps_changed,
                audio_removed=config.remove_audio,
                resolution_changed=bool(resolution_changed),
                loop_start_frame=loop_start_frame,
                loop_end_frame=loop_end_frame,
            )

        except Exception as e:
            return self._create_error_result(config, f"预处理失败: {e}")

    def _get_cache_path(self, cache_key: str) -> Path:
        """获取缓存路径（使用分片存储）"""
        subdir = self.cache_dir / cache_key[:2]
        subdir.mkdir(parents=True, exist_ok=True)
        return subdir / f"{cache_key}.mp4"

    def _create_error_result(self, config: PreprocessConfig, error_message: str) -> PreprocessResult:
        """创建错误结果"""
        return PreprocessResult(
            success=False,
            output_path=Path(""),
            original_fps=0.0,
            target_fps=config.target_fps,
            fps_changed=False,
            audio_removed=False,
            resolution_changed=False,
            error_message=error_message,
        )

    def _process_with_ffmpeg(
        self,
        input_path: Path,
        output_path: Path,
        config: PreprocessConfig,
        original_fps: float,
        width: int,
        height: int,
        total_frames: int,
        ping_pong: bool,
    ) -> Tuple[bool, Optional[str]]:
        """使用 ffmpeg 处理视频"""
        # 构建 ffmpeg 命令
        cmd = ["ffmpeg", "-i", str(input_path), "-y"]

        scale_filter = None
        if config.normalize_resolution:
            if config.target_width and config.target_height:
                # 指定宽高
                scale_filter = f"scale={config.target_width}:{config.target_height}"
            elif config.target_width:
                # 保持宽高比，指定宽度
                scale_filter = f"scale={config.target_width}:-1"
            elif config.target_height:
                # 保持宽高比，指定高度
                scale_filter = f"scale=-1:{config.target_height}"
            else:
                scale_filter = None

        if ping_pong:
            normalized_frames = max(
                2,
                round(total_frames * config.target_fps / original_fps)
                if original_fps > 0
                else total_frames,
            )
            filters = [f"fps={config.target_fps:g}"]
            if scale_filter:
                filters.append(scale_filter)
            filters.extend(["format=yuv420p", "setpts=PTS-STARTPTS"])
            graph = (
                f"[0:v]{','.join(filters)},split=2[forward][reverse_source];"
                f"[reverse_source]trim=start_frame=1:end_frame={normalized_frames - 1},"
                "reverse,setpts=PTS-STARTPTS[reverse];"
                "[forward][reverse]concat=n=2:v=1:a=0[v]"
            )
            cmd.extend(["-filter_complex", graph, "-map", "[v]"])
        else:
            # 帧率转换
            if abs(original_fps - config.target_fps) > 0.1:
                cmd.extend(["-r", str(config.target_fps)])
            if scale_filter:
                cmd.extend(["-vf", scale_filter])

        # 移除音轨
        if config.remove_audio:
            cmd.extend(["-an"])
        else:
            if ping_pong:
                cmd.extend(["-map", "0:a?"])
            cmd.extend(["-c:a", "copy"])

        # 视频编码
        cmd.extend([
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-preset", "medium", "-crf", "23",
        ])

        # 输出路径
        cmd.append(str(output_path))

        # 执行 ffmpeg
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,  # 5 分钟超时
            )

            if result.returncode != 0:
                error_msg = result.stderr if result.stderr else "ffmpeg 执行失败"
                logger.error(f"ffmpeg 失败: {error_msg}")
                return False, error_msg

            return True, None

        except subprocess.TimeoutExpired:
            return False, "ffmpeg 执行超时"
        except FileNotFoundError:
            return False, "ffmpeg 未安装，请先安装 ffmpeg"
        except Exception as e:
            return False, f"ffmpeg 执行异常: {e}"

    def _detect_loop_boundary(self, video_path: Path) -> Tuple[Optional[int], Optional[int]]:
        """
        检测循环边界。

        通过比较首尾帧的相似度来判断视频是否可循环播放。
        如果首尾帧相似，返回建议的循环起止帧。

        Args:
            video_path: 视频路径

        Returns:
            (起始帧, 结束帧) 或 (None, None)
        """
        try:
            cap = cv2.VideoCapture(str(video_path))
            if not cap.isOpened():
                return None, None

            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if total_frames < 10:
                cap.release()
                return None, None

            # 读取首帧
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, first_frame = cap.read()
            if not ret:
                cap.release()
                return None, None

            # 读取末帧
            cap.set(cv2.CAP_PROP_POS_FRAMES, total_frames - 1)
            ret, last_frame = cap.read()
            if not ret:
                cap.release()
                return None, None

            cap.release()

            # 计算帧相似度（使用结构相似度 SSIM）
            similarity = self._calculate_frame_similarity(first_frame, last_frame)

            # 相似度高于阈值，认为可循环
            if similarity > 0.9:
                # 建议从第 1 帧开始，到倒数第 2 帧结束（避免首尾完全重复）
                return 1, total_frames - 2

            return None, None

        except Exception as e:
            logger.warning(f"循环边界检测失败: {e}")
            return None, None

    def _calculate_frame_similarity(self, frame1: np.ndarray, frame2: np.ndarray) -> float:
        """
        计算两帧的相似度。

        使用均方误差（MSE）的归一化版本。

        Args:
            frame1: 第一帧
            frame2: 第二帧

        Returns:
            相似度分数 (0-1)
        """
        # 转换为灰度图
        gray1 = cv2.cvtColor(frame1, cv2.COLOR_BGR2GRAY)
        gray2 = cv2.cvtColor(frame2, cv2.COLOR_BGR2GRAY)

        # 调整大小确保尺寸一致
        if gray1.shape != gray2.shape:
            gray2 = cv2.resize(gray2, (gray1.shape[1], gray1.shape[0]))

        # 计算均方误差
        mse = np.mean((gray1.astype(float) - gray2.astype(float)) ** 2)

        # 归一化为相似度分数 (0-1)
        # MSE 越小，相似度越高
        # 假设最大 MSE 为 255^2 (完全不同的像素)
        max_mse = 255.0 ** 2
        similarity = 1.0 - (mse / max_mse)

        return max(0.0, min(1.0, similarity))

    def clear_cache(self) -> int:
        """
        清除缓存。

        Returns:
            删除的文件数量
        """
        count = 0
        if self.cache_dir.exists():
            for cache_file in self.cache_dir.rglob("*.mp4"):
                try:
                    cache_file.unlink()
                    count += 1
                except Exception as e:
                    logger.warning(f"删除缓存文件失败 {cache_file}: {e}")
        return count

    def get_cache_stats(self) -> dict:
        """
        获取缓存统计。

        Returns:
            缓存统计信息
        """
        if not self.cache_dir.exists():
            return {"total_files": 0, "total_size_mb": 0.0}

        total_files = 0
        total_size = 0

        for cache_file in self.cache_dir.rglob("*.mp4"):
            total_files += 1
            total_size += cache_file.stat().st_size

        return {
            "total_files": total_files,
            "total_size_mb": total_size / (1024 * 1024),
        }
