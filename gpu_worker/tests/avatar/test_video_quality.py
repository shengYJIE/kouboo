"""
人物视频质检测试。

测试策略：
1. 人脸检测：单人/多人/无人脸
2. 质量评估：模糊、分辨率、人脸大小
3. 时长验证：过短/过长/正常
4. 帧率检测：标准/异常
5. 综合评分：EXCELLENT/GOOD/POOR/REJECTED
"""

import importlib.util
import shutil
from pathlib import Path

import pytest

from worker.capabilities.avatar.schemas import (
    IssueType,
    VideoQuality,
)

# 检查依赖
CV2_AVAILABLE = importlib.util.find_spec("cv2") is not None


@pytest.fixture
def validator():
    """创建质检器"""
    if not CV2_AVAILABLE:
        pytest.skip("opencv-python 未安装")

    from worker.capabilities.avatar.quality import VideoQualityValidator
    return VideoQualityValidator()


# Check if FFmpeg is available
FFMPEG_AVAILABLE = shutil.which("ffmpeg") is not None


class TestDurationValidation:
    """时长验证测试"""

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_too_short_video(self, validator, tmp_path):
        """测试过短视频 (< 3 秒)"""
        from tests.fixtures.media_generator import generate_test_video

        video_path = generate_test_video(
            tmp_path / "too_short.mp4",
            duration_ms=2000,  # 2 seconds < MIN_DURATION (3s)
            width=640,
            height=480,
            fps=25.0
        )

        result = validator.validate(video_path)

        assert not result.valid, "Too-short video should be invalid"
        assert result.quality == VideoQuality.REJECTED
        assert any(issue.issue_type == IssueType.TOO_SHORT for issue in result.issues)
        assert result.duration < validator.MIN_DURATION

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_too_long_video(self, validator, tmp_path):
        """测试过长视频 (> 60 秒)"""
        from tests.fixtures.media_generator import generate_test_video

        video_path = generate_test_video(
            tmp_path / "too_long.mp4",
            duration_ms=65000,  # 65 seconds > MAX_DURATION (60s)
            width=640,
            height=480,
            fps=25.0
        )

        result = validator.validate(video_path)

        # Too long is a warning, not rejection
        assert any(issue.issue_type == IssueType.TOO_LONG for issue in result.issues)
        assert result.duration > validator.MAX_DURATION

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_normal_duration(self, validator, tmp_path):
        """测试正常时长 (3-60 秒)"""
        from tests.fixtures.media_generator import generate_test_video

        video_path = generate_test_video(
            tmp_path / "normal.mp4",
            duration_ms=5000,  # 5 seconds - within range
            width=640,
            height=480,
            fps=25.0
        )

        result = validator.validate(video_path)

        # No duration-related issues
        assert not any(issue.issue_type in [IssueType.TOO_SHORT, IssueType.TOO_LONG] for issue in result.issues)
        assert validator.MIN_DURATION <= result.duration <= validator.MAX_DURATION


class TestFramerateValidation:
    """帧率验证测试"""

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_non_standard_framerate(self, validator, tmp_path):
        """测试非标准帧率"""
        from tests.fixtures.media_generator import generate_test_video

        video_path = generate_test_video(
            tmp_path / "weird_fps.mp4",
            duration_ms=4000,
            width=640,
            height=480,
            fps=17.5  # Non-standard FPS
        )

        result = validator.validate(video_path)

        # Should report non-standard FPS as info
        assert any(issue.issue_type == IssueType.INCONSISTENT_FRAMERATE for issue in result.issues)

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_standard_framerate(self, validator, tmp_path):
        """测试标准帧率 (25 fps)"""
        from tests.fixtures.media_generator import generate_test_video

        video_path = generate_test_video(
            tmp_path / "standard_fps.mp4",
            duration_ms=4000,
            width=640,
            height=480,
            fps=25.0  # Standard FPS
        )

        result = validator.validate(video_path)

        # No FPS issues
        assert not any(issue.issue_type == IssueType.INCONSISTENT_FRAMERATE for issue in result.issues)


class TestResolutionValidation:
    """分辨率验证测试"""

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_low_resolution(self, validator, tmp_path):
        """测试低分辨率 (< 512px)"""
        from tests.fixtures.media_generator import generate_test_video

        video_path = generate_test_video(
            tmp_path / "low_res.mp4",
            duration_ms=4000,
            width=320,  # < MIN_RESOLUTION (512)
            height=240,
            fps=25.0
        )

        result = validator.validate(video_path)

        assert not result.valid
        assert any(issue.issue_type == IssueType.LOW_RESOLUTION for issue in result.issues)


class TestBlurDetection:
    """模糊检测测试"""

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_blur_detection(self, validator, tmp_path):
        """测试模糊检测"""
        from tests.fixtures.media_generator import generate_blurry_video

        video_path = generate_blurry_video(
            tmp_path / "blurry.mp4",
            duration_ms=4000,
            blur_amount=30,  # High blur
            width=640,
            height=480
        )

        result = validator.validate(video_path)

        # Should detect blur
        assert result.is_blurry
        assert result.blur_score is not None
        assert result.blur_score < validator.BLUR_THRESHOLD
        assert any(issue.issue_type == IssueType.BLUR for issue in result.issues)


class TestFaceCountValidation:
    """人脸数量验证测试"""

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_no_face_detected(self, validator, tmp_path):
        """测试无人脸检测：应拒绝并标记 NO_FACE"""
        from tests.fixtures.media_generator import generate_test_video
        from unittest.mock import patch
        from worker.capabilities.avatar.schemas import FaceDetectionResult, FaceCount

        # 生成合法的合成视频
        video_path = generate_test_video(
            tmp_path / "no_face.mp4",
            duration_ms=4000,
            width=640,
            height=480,
            fps=25.0
        )

        # 注入 _detect_faces 返回 NONE
        with patch.object(validator, '_detect_faces') as mock_detect:
            mock_detect.return_value = FaceDetectionResult(
                face_count=FaceCount.NONE,
                bounding_boxes=[],
                confidences=[]
            )

            result = validator.validate(video_path)

        # 验证：无效、拒绝、NO_FACE 问题
        assert not result.valid, "Video with no face should be invalid"
        assert result.quality == VideoQuality.REJECTED
        assert any(issue.issue_type == IssueType.NO_FACE for issue in result.issues), \
            f"Expected NO_FACE issue, got {[i.issue_type for i in result.issues]}"

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_multiple_faces_detected(self, validator, tmp_path):
        """测试多人脸检测：应拒绝并标记 MULTIPLE_FACES"""
        from tests.fixtures.media_generator import generate_test_video
        from unittest.mock import patch
        from worker.capabilities.avatar.schemas import FaceDetectionResult, FaceCount

        # 生成合法的合成视频
        video_path = generate_test_video(
            tmp_path / "multiple_faces.mp4",
            duration_ms=4000,
            width=640,
            height=480,
            fps=25.0
        )

        # 注入 _detect_faces 返回 MULTIPLE
        with patch.object(validator, '_detect_faces') as mock_detect:
            mock_detect.return_value = FaceDetectionResult(
                face_count=FaceCount.MULTIPLE,
                bounding_boxes=[(50, 50, 100, 100), (200, 200, 100, 100)],
                confidences=[0.95, 0.92]
            )

            result = validator.validate(video_path)

        # 验证：无效、拒绝、MULTIPLE_FACES 问题
        assert not result.valid, "Video with multiple faces should be invalid"
        assert result.quality == VideoQuality.REJECTED
        assert any(issue.issue_type == IssueType.MULTIPLE_FACES for issue in result.issues), \
            f"Expected MULTIPLE_FACES issue, got {[i.issue_type for i in result.issues]}"


class TestDecodeFailure:
    """解码失败测试"""

    def test_decode_failure(self, validator):
        """测试解码失败"""
        video_path = Path("nonexistent.mp4")
        result = validator.validate(video_path)

        assert not result.valid
        assert result.quality == VideoQuality.REJECTED
        assert any(issue.issue_type == IssueType.DECODE_FAILURE for issue in result.issues)
