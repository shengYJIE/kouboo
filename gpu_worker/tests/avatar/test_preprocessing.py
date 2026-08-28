"""
人物视频预处理测试。

测试策略：
1. 音轨移除
2. 帧率标准化
3. 分辨率标准化
4. 循环边界检测
5. 预处理结果缓存
"""

import importlib.util
import shutil
from pathlib import Path

import pytest

from worker.capabilities.avatar.schemas import PreprocessConfig

# 检查依赖
CV2_AVAILABLE = importlib.util.find_spec("cv2") is not None

# Check FFmpeg availability
FFMPEG_AVAILABLE = shutil.which("ffmpeg") is not None


@pytest.fixture
def preprocessor(tmp_path):
    """创建预处理器"""
    if not CV2_AVAILABLE:
        pytest.skip("opencv-python 未安装")

    try:
        from worker.capabilities.avatar.prepare import VideoPreprocessor
        return VideoPreprocessor(cache_dir=tmp_path / "avatar_cache")
    except Exception as e:
        pytest.skip(f"无法加载预处理器: {e}")


class TestAudioRemoval:
    """音轨移除测试"""

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_remove_audio_track(self, preprocessor, tmp_path):
        """测试移除音轨"""
        from tests.fixtures.media_generator import generate_test_video

        video_path = generate_test_video(
            tmp_path / "with_audio.mp4",
            duration_ms=4000,
            with_audio=True
        )

        config = PreprocessConfig(remove_audio=True, target_fps=25.0)
        result = preprocessor.preprocess(video_path, config)

        assert result.success
        assert result.audio_removed


class TestFramerateNormalization:
    """帧率标准化测试"""

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_normalize_30fps_to_25fps(self, preprocessor, tmp_path):
        """测试 30fps -> 25fps"""
        from tests.fixtures.media_generator import generate_test_video

        video_path = generate_test_video(
            tmp_path / "30fps.mp4",
            duration_ms=4000,
            fps=30.0
        )

        config = PreprocessConfig(target_fps=25.0)
        result = preprocessor.preprocess(video_path, config)

        assert result.success
        assert result.fps_changed
        assert abs(result.original_fps - 30.0) < 1.0
        assert abs(result.target_fps - 25.0) < 0.1

    @pytest.mark.skipif(not CV2_AVAILABLE or not FFMPEG_AVAILABLE, reason="需要 OpenCV 和 FFmpeg")
    def test_already_25fps(self, preprocessor, tmp_path):
        """测试已经是 25fps"""
        from tests.fixtures.media_generator import generate_test_video

        video_path = generate_test_video(
            tmp_path / "25fps.mp4",
            duration_ms=4000,
            fps=25.0
        )

        config = PreprocessConfig(target_fps=25.0)
        result = preprocessor.preprocess(video_path, config)

        assert result.success
        assert not result.fps_changed


class TestErrorHandling:
    """错误处理测试"""

    def test_invalid_video_path(self, preprocessor):
        """测试无效视频路径"""
        video_path = Path("nonexistent.mp4")
        config = PreprocessConfig()
        result = preprocessor.preprocess(video_path, config)

        assert not result.success
        assert result.error_message is not None

    @pytest.mark.skipif(not CV2_AVAILABLE, reason="需要 OpenCV")
    def test_corrupted_video(self, preprocessor, tmp_path):
        """测试损坏的视频"""
        video_path = tmp_path / "corrupted.mp4"
        # 创建空文件模拟损坏视频
        video_path.write_bytes(b"invalid video data")

        config = PreprocessConfig()
        result = preprocessor.preprocess(video_path, config)

        assert not result.success
        assert result.error_message is not None


class TestPingPongPreprocessing:
    def test_non_loopable_source_uses_endpoint_trimmed_pingpong_graph(
        self, tmp_path, monkeypatch, request
    ):
        import importlib
        import sys
        from types import ModuleType, SimpleNamespace
        from unittest.mock import MagicMock

        fake_cv2 = ModuleType("cv2")
        fake_cv2.CAP_PROP_FPS = 1
        fake_cv2.CAP_PROP_FRAME_WIDTH = 2
        fake_cv2.CAP_PROP_FRAME_HEIGHT = 3
        fake_cv2.CAP_PROP_FRAME_COUNT = 4
        capture = MagicMock()
        capture.isOpened.return_value = True
        capture.get.side_effect = lambda prop: {
            fake_cv2.CAP_PROP_FPS: 25.0,
            fake_cv2.CAP_PROP_FRAME_WIDTH: 320,
            fake_cv2.CAP_PROP_FRAME_HEIGHT: 240,
            fake_cv2.CAP_PROP_FRAME_COUNT: 5,
        }[prop]
        fake_cv2.VideoCapture = MagicMock(return_value=capture)
        monkeypatch.setitem(sys.modules, "cv2", fake_cv2)
        module_name = "worker.capabilities.avatar.prepare"
        sys.modules.pop(module_name, None)
        request.addfinalizer(lambda: sys.modules.pop(module_name, None))

        prepare = importlib.import_module(module_name)
        preprocessor = prepare.VideoPreprocessor(tmp_path / "cache")
        monkeypatch.setattr(
            preprocessor, "_detect_loop_boundary", lambda _path: (None, None)
        )

        captured = {}

        def fake_run(cmd, **_kwargs):
            captured["cmd"] = cmd
            return SimpleNamespace(returncode=0, stderr="")

        monkeypatch.setattr(prepare.subprocess, "run", fake_run)
        source = tmp_path / "source.mp4"
        source.write_bytes(b"video")

        result = preprocessor.preprocess(
            source,
            PreprocessConfig(
                target_fps=25.0,
                remove_audio=True,
                detect_loop_boundary=True,
                normalize_resolution=True,
                target_width=160,
                target_height=120,
            ),
        )

        assert result.success
        command = captured["cmd"]
        assert "-filter_complex" in command
        graph = command[command.index("-filter_complex") + 1]
        assert graph.index("fps=25") < graph.index("split")
        assert graph.index("scale=160:120") < graph.index("split")
        assert "trim=start_frame=1:end_frame=4" in graph
        assert "reverse" in graph
        assert "concat=n=2:v=1:a=0" in graph
        assert "-an" in command

        monkeypatch.setattr(
            preprocessor, "_detect_loop_boundary", lambda _path: (1, 3)
        )
        seamless_source = tmp_path / "seamless.mp4"
        seamless_source.write_bytes(b"video")
        result = preprocessor.preprocess(
            seamless_source,
            PreprocessConfig(
                target_fps=25.0,
                remove_audio=True,
                detect_loop_boundary=True,
            ),
        )
        assert result.success
        assert "-filter_complex" not in captured["cmd"]

    @pytest.mark.parametrize(
        ("source_fps", "colors"),
        (
            (25.0, ((0, 0, 0), (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255))),
            (
                30.0,
                (
                    (0, 0, 0),
                    (255, 0, 0),
                    (0, 255, 0),
                    (0, 0, 255),
                    (255, 255, 255),
                    (0, 255, 255),
                ),
            ),
        ),
    )
    @pytest.mark.skipif(
        not CV2_AVAILABLE or not FFMPEG_AVAILABLE,
        reason="requires OpenCV and FFmpeg",
    )
    def test_pingpong_cycle_has_no_duplicate_turn_or_loop_boundary(
        self, preprocessor, tmp_path, source_fps, colors
    ):
        import cv2
        import numpy as np

        from tests.fixtures.media_generator import ffprobe_json, stream_types

        source = tmp_path / f"distinct_frames_{source_fps:g}.avi"
        writer = cv2.VideoWriter(
            str(source), cv2.VideoWriter_fourcc(*"MJPG"), source_fps, (64, 64)
        )
        assert writer.isOpened()
        for color in colors:
            writer.write(np.full((64, 64, 3), color, dtype=np.uint8))
        writer.release()

        result = preprocessor.preprocess(
            source,
            PreprocessConfig(
                target_fps=25.0,
                remove_audio=True,
                detect_loop_boundary=True,
            ),
        )
        assert result.success, result.error_message

        capture = cv2.VideoCapture(str(result.output_path))
        fps = capture.get(cv2.CAP_PROP_FPS)
        frames = []
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            frames.append(frame)
        capture.release()

        assert fps == pytest.approx(25.0, abs=0.1)
        normalized_frames = round(len(colors) * 25.0 / source_fps)
        assert len(frames) == 2 * normalized_frames - 2

        def mean_difference(left, right):
            return np.mean(
                np.abs(left.astype(np.float32) - right.astype(np.float32))
            )

        for index in range(1, normalized_frames - 1):
            assert mean_difference(frames[index], frames[-index]) < 3.0
        assert mean_difference(
            frames[normalized_frames - 1], frames[normalized_frames]
        ) > 20.0
        assert mean_difference(frames[-1], frames[0]) > 20.0

        probe = ffprobe_json(result.output_path)
        assert stream_types(probe) == {"video"}
        video = next(
            stream for stream in probe["streams"]
            if stream["codec_type"] == "video"
        )
        assert video["codec_name"] == "h264"
        assert video["pix_fmt"] == "yuv420p"
