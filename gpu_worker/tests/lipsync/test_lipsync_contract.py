"""
LstmSync 唇形同步测试。

测试策略：
1. 缓存键一致性和差异性
2. 请求参数验证
3. 结果验证
4. 缓存管理
"""

import pytest
from pathlib import Path

from worker.capabilities.lipsync.schemas import (
    LipsyncRequest,
    LipsyncResult,
    LipsyncQuality,
)


class TestLipsyncRequest:
    """唇形同步请求测试"""

    def test_default_pads(self, tmp_path):
        """测试默认 padding"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        audio_path.write_bytes(b"audio")
        video_path.write_bytes(b"video")

        request = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
        )

        assert request.pads == [0, 10, 0, 0]

    def test_custom_pads(self, tmp_path):
        """测试自定义 padding"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        audio_path.write_bytes(b"audio")
        video_path.write_bytes(b"video")

        request = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
            pads=[5, 15, 5, 5],
        )

        assert request.pads == [5, 15, 5, 5]

    def test_cache_key_generation(self, tmp_path):
        """测试缓存键生成"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        audio_path.write_bytes(b"audio")
        video_path.write_bytes(b"video")

        request = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
        )

        cache_key = request.cache_key()
        assert cache_key is not None
        assert len(cache_key) == 64  # SHA-256 hex digest

    def test_cache_key_consistency(self, tmp_path):
        """测试缓存键一致性"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        audio_path.write_bytes(b"audio")
        video_path.write_bytes(b"video")

        request1 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
        )

        request2 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
        )

        assert request1.cache_key() == request2.cache_key()

    def test_cache_key_changes_on_audio_modification(self, tmp_path):
        """测试音频修改后缓存键变化"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        audio_path.write_bytes(b"audio")
        video_path.write_bytes(b"video")

        request1 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
        )
        key1 = request1.cache_key()

        # 修改音频
        import time
        time.sleep(0.1)
        audio_path.write_bytes(b"modified audio")

        request2 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
        )
        key2 = request2.cache_key()

        assert key1 != key2

    def test_cache_key_changes_on_video_modification(self, tmp_path):
        """测试视频修改后缓存键变化"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        audio_path.write_bytes(b"audio")
        video_path.write_bytes(b"video")

        request1 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
        )
        key1 = request1.cache_key()

        # 修改视频
        import time
        time.sleep(0.1)
        video_path.write_bytes(b"modified video")

        request2 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
        )
        key2 = request2.cache_key()

        assert key1 != key2

    def test_cache_key_changes_on_pads(self, tmp_path):
        """测试 padding 变化后缓存键变化"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        audio_path.write_bytes(b"audio")
        video_path.write_bytes(b"video")

        request1 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
            pads=[0, 10, 0, 0],
        )

        request2 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
            pads=[5, 15, 5, 5],
        )

        assert request1.cache_key() != request2.cache_key()

    def test_cache_key_changes_on_audio_version(self, tmp_path):
        """测试音频版本变化后缓存键变化"""
        audio_path = tmp_path / "audio.wav"
        video_path = tmp_path / "video.mp4"
        audio_path.write_bytes(b"audio")
        video_path.write_bytes(b"video")

        request1 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
            audio_version=1,
        )

        request2 = LipsyncRequest(
            audio_path=audio_path,
            video_path=video_path,
            audio_version=2,
        )

        assert request1.cache_key() != request2.cache_key()


class TestLipsyncResult:
    """唇形同步结果测试"""

    def test_success_result(self, tmp_path):
        """测试成功结果"""
        output_path = tmp_path / "output.mp4"

        result = LipsyncResult(
            success=True,
            output_path=output_path,
            duration=5.0,
            from_cache=False,
        )

        assert result.success
        assert result.output_path == output_path
        assert result.duration == 5.0
        assert not result.from_cache
        assert result.error_message is None

    def test_cached_result(self, tmp_path):
        """测试缓存结果"""
        output_path = tmp_path / "output.mp4"

        result = LipsyncResult(
            success=True,
            output_path=output_path,
            duration=0.1,
            from_cache=True,
            cache_key="abc123",
        )

        assert result.success
        assert result.from_cache
        assert result.cache_key == "abc123"

    def test_error_result(self, tmp_path):
        """测试错误结果"""
        result = LipsyncResult(
            success=False,
            output_path=Path(""),
            duration=0.0,
            error_message="处理失败",
        )

        assert not result.success
        assert result.error_message == "处理失败"


class TestLipsyncQuality:
    """唇形同步质量测试"""

    def test_quality_from_perfect_scores(self):
        """测试完美分数的质量评估"""
        frame_scores = [1.0] * 100

        quality = LipsyncQuality.from_frame_scores(frame_scores)

        assert quality.avg_score == 1.0
        assert quality.min_score == 1.0
        assert quality.max_score == 1.0
        assert quality.std_score == 0.0
        assert quality.sync_score == 1.0
        assert quality.confidence > 0.9

    def test_quality_from_varying_scores(self):
        """测试变化分数的质量评估"""
        frame_scores = [0.8, 0.9, 0.85, 0.95, 0.7, 0.9, 0.85]

        quality = LipsyncQuality.from_frame_scores(frame_scores)

        assert 0.7 <= quality.avg_score <= 0.95
        assert quality.min_score == 0.7
        assert quality.max_score == 0.95
        assert quality.std_score > 0.0
        # 同步分数应该因标准差而降低
        assert quality.sync_score < quality.avg_score

    def test_quality_from_poor_scores(self):
        """测试低分的质量评估"""
        frame_scores = [0.3, 0.4, 0.2, 0.5, 0.35]

        quality = LipsyncQuality.from_frame_scores(frame_scores)

        assert quality.avg_score < 0.5
        assert quality.sync_score < 0.5
        assert quality.confidence < 0.5

    def test_quality_from_empty_scores(self):
        """测试空分数的质量评估"""
        frame_scores = []

        quality = LipsyncQuality.from_frame_scores(frame_scores)

        assert quality.sync_score == 0.0
        assert quality.confidence == 0.0
        assert quality.avg_score == 0.0

    def test_quality_stability_penalty(self):
        """测试稳定性惩罚"""
        # 高平均分但不稳定
        unstable_scores = [0.9, 0.3, 0.95, 0.2, 0.9, 0.25]
        unstable_quality = LipsyncQuality.from_frame_scores(unstable_scores)

        # 稍低平均分但稳定
        stable_scores = [0.7, 0.72, 0.68, 0.71, 0.69, 0.73]
        stable_quality = LipsyncQuality.from_frame_scores(stable_scores)

        # 稳定的应该有更高的同步分数和置信度
        assert stable_quality.sync_score > unstable_quality.sync_score
        assert stable_quality.confidence > unstable_quality.confidence
