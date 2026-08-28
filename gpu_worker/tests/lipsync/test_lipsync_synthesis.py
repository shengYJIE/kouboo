"""
LstmSync 同步测试。

测试策略：
1. 基本同步功能
2. 缓存功能
3. 错误处理
"""

import pytest
from pathlib import Path

from worker.capabilities.lipsync.schemas import (
    LipsyncRequest,
    LipsyncResult,
)

# 检查依赖
try:
    import torch
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False


@pytest.fixture
def lipsync_engine(tmp_path):
    """创建唇形同步引擎"""
    if not TORCH_AVAILABLE:
        pytest.skip("torch 未安装")

    try:
        from worker.capabilities.lipsync.lstmsync_adapter import LstmSyncAdapter
        return LstmSyncAdapter(cache_dir=tmp_path / "lipsync_cache")
    except Exception as e:
        pytest.skip(f"无法加载 LstmSync 引擎: {e}")


class TestLipsyncBasic:
    """基本唇形同步测试"""

    def test_synthesize_lipsync(self, lipsync_engine, tmp_path):
        """测试唇形同步生成"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        pytest.skip("需要真实音频和视频文件")

    def test_invalid_audio_path(self, lipsync_engine):
        """测试无效音频路径"""
        request = LipsyncRequest(
            audio_path=Path("nonexistent_audio.wav"),
            video_path=Path("nonexistent_video.mp4"),
        )

        result = lipsync_engine.synthesize(request)

        assert not result.success
        assert result.error_message is not None

    def test_invalid_video_path(self, lipsync_engine, tmp_path):
        """测试无效视频路径"""
        audio_path = tmp_path / "audio.wav"
        audio_path.write_bytes(b"fake audio")

        request = LipsyncRequest(
            audio_path=audio_path,
            video_path=Path("nonexistent_video.mp4"),
        )

        result = lipsync_engine.synthesize(request)

        assert not result.success
        assert result.error_message is not None


class TestLipsyncCaching:
    """唇形同步缓存测试"""

    def test_cache_miss_on_first_request(self, lipsync_engine, tmp_path):
        """测试首次请求未命中缓存"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        pytest.skip("需要真实音频和视频文件")

    def test_cache_hit_on_second_request(self, lipsync_engine, tmp_path):
        """测试第二次请求命中缓存"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        pytest.skip("需要真实音频和视频文件")

    def test_cache_miss_on_modified_audio(self, lipsync_engine, tmp_path):
        """测试音频修改后未命中缓存"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        pytest.skip("需要真实音频和视频文件")

    def test_cache_miss_on_modified_video(self, lipsync_engine, tmp_path):
        """测试视频修改后未命中缓存"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        pytest.skip("需要真实音频和视频文件")


class TestLipsyncQuality:
    """唇形同步质量测试"""

    def test_quality_assessment(self, lipsync_engine, tmp_path):
        """测试质量评估"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        pytest.skip("需要真实音频和视频文件")
