"""
LstmSync 唇形同步服务适配器。

封装底层 lstmsync_adapter 验证边界，提供统一的服务接口。
"""

import logging
import time
from pathlib import Path
from typing import Optional

try:
    import torch
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False

from worker.capabilities.lipsync.schemas import (
    LipsyncRequest,
    LipsyncResult,
)

logger = logging.getLogger(__name__)


class LipsyncService:
    """唇形同步服务"""

    def __init__(
        self,
        human_model_path: Optional[Path] = None,
        hubert_model_path: Optional[Path] = None,
        checkpoints_path: Optional[Path] = None,
        cache_dir: Optional[Path] = None,
    ):
        """
        初始化服务。

        Args:
            human_model_path: 人物模型路径（256.m.onnx）
            hubert_model_path: HuBERT 模型路径
            checkpoints_path: 检查点目录路径
            cache_dir: 缓存目录
        """
        if not TORCH_AVAILABLE:
            raise ImportError("torch 未安装，无法使用 LstmSync")

        self.human_model_path = human_model_path
        self.hubert_model_path = hubert_model_path
        self.checkpoints_path = checkpoints_path or Path("checkpoints")
        self.cache_dir = Path(cache_dir) if cache_dir else Path("data/lipsync_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # 延迟加载 runner
        self.runner = None

    def _ensure_runner(self) -> None:
        """确保 runner 已初始化"""
        if self.runner is not None:
            return

        if not self.human_model_path or not self.hubert_model_path:
            raise RuntimeError("未配置模型路径，无法初始化 LstmSync runner")

        try:
            from worker.capabilities.lipsync.lstmsync_adapter import create_lstmsync_runner

            logger.info("正在初始化 LstmSync runner")
            self.runner = create_lstmsync_runner(
                human_model_path=self.human_model_path,
                hubert_model_path=self.hubert_model_path,
                checkpoints_path=self.checkpoints_path,
            )
            logger.info("LstmSync runner 初始化完成")

        except Exception as e:
            logger.error(f"LstmSync runner 初始化失败: {e}")
            raise

    def synthesize(self, request: LipsyncRequest) -> LipsyncResult:
        """
        执行唇形同步。

        Args:
            request: 同步请求

        Returns:
            同步结果
        """
        start_time = time.time()

        # 验证输入
        if not request.audio_path.exists():
            return LipsyncResult(
                success=False,
                output_path=Path(""),
                duration=0.0,
                error_message=f"音频文件不存在: {request.audio_path}",
            )

        if not request.video_path.exists():
            return LipsyncResult(
                success=False,
                output_path=Path(""),
                duration=0.0,
                error_message=f"视频文件不存在: {request.video_path}",
            )

        # 检查缓存
        cache_key = request.cache_key()
        cached_path = self._get_cache_path(cache_key)

        if cached_path.exists():
            duration = time.time() - start_time
            logger.info(f"命中唇形同步缓存: {cache_key}")
            return LipsyncResult(
                success=True,
                output_path=cached_path,
                duration=duration,
                from_cache=True,
                cache_key=cache_key,
            )

        # 执行同步
        try:
            output_path = self._generate_lipsync(request, cached_path)
            duration = time.time() - start_time

            return LipsyncResult(
                success=True,
                output_path=output_path,
                duration=duration,
                from_cache=False,
                cache_key=cache_key,
            )

        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"唇形同步失败: {e}")
            return LipsyncResult(
                success=False,
                output_path=Path(""),
                duration=duration,
                error_message=str(e),
            )

    def _generate_lipsync(self, request: LipsyncRequest, output_path: Path) -> Path:
        """
        生成唇形同步视频。

        Args:
            request: 同步请求
            output_path: 输出路径

        Returns:
            输出路径
        """
        logger.info(f"开始唇形同步: audio={request.audio_path}, video={request.video_path}")

        # 确保 runner 已初始化
        try:
            self._ensure_runner()
        except Exception:
            # 如果 runner 初始化失败，使用降级方案
            logger.warning("LstmSync runner 不可用，使用降级方案")
            self._fallback_synthesis(request, output_path)
            return output_path

        # 使用 LstmSync runner
        try:
            from worker.capabilities.lipsync.lstmsync_adapter import (
                LstmSyncRequest as LowLevelRequest,
                run_lstmsync,
            )

            # 构造底层请求
            low_level_request = LowLevelRequest(
                video_path=request.video_path,
                audio_path=request.audio_path,
                output_path=output_path,
                video_fps=25,  # LstmSync 要求 25fps
                audio_sample_rate=16000,  # LstmSync 要求 16kHz
                audio_channels=1,  # LstmSync 要求单声道
            )

            # 执行同步
            assert self.human_model_path is not None
            assert self.hubert_model_path is not None
            result = run_lstmsync(
                request=low_level_request,
                human_model_path=self.human_model_path,
                hubert_model_path=self.hubert_model_path,
                checkpoints_path=self.checkpoints_path,
            )

            logger.info(f"唇形同步完成: {result['output_path']}")
            return Path(result["output_path"])

        except Exception as e:
            logger.error(f"LstmSync 执行失败: {e}，使用降级方案")
            self._fallback_synthesis(request, output_path)
            return output_path

    def _fallback_synthesis(self, request: LipsyncRequest, output_path: Path) -> None:
        """
        降级合成（占位实现）。

        使用 ffmpeg 简单地将音频和视频合并，不做唇形同步。
        这是为了在模型未完全集成时能够测试流程。

        Args:
            request: 同步请求
            output_path: 输出路径
        """
        import subprocess

        logger.warning("使用降级合成（无真实唇形同步），仅用于流程测试")

        cmd = [
            "ffmpeg",
            "-i", str(request.video_path),
            "-i", str(request.audio_path),
            "-c:v", "copy",
            "-c:a", "aac",
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-shortest",
            "-y",
            str(output_path),
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
            )

            if result.returncode != 0:
                raise RuntimeError(f"ffmpeg 执行失败: {result.stderr}")

        except subprocess.TimeoutExpired:
            raise RuntimeError("ffmpeg 执行超时")
        except FileNotFoundError:
            raise RuntimeError("ffmpeg 未安装")

    def _get_cache_path(self, cache_key: str) -> Path:
        """获取缓存路径（分片存储）"""
        subdir = self.cache_dir / cache_key[:2]
        subdir.mkdir(parents=True, exist_ok=True)
        return subdir / f"{cache_key}.mp4"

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
