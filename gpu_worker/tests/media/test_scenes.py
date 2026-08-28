"""
Scene rendering tests.

Requirements from implementation plan:
1. Each sentence has at most one Scene; modes only allow none/pip/fullscreen
2. PIP coordinates/scale must be within canvas bounds, repeatable transform to 1080×1920
3. Asset shorter than sentence: loop/freeze; longer: trim; output duration exactly matches sentence
4. Fullscreen asset covers avatar but caption layer maintains design rules
"""

import pytest
import shutil
import subprocess
from pathlib import Path
from dataclasses import dataclass
from worker.media.scenes import (
    AssetInfo,
    SceneRenderRequest,
    get_asset_info,
    validate_storyboard_video_asset,
)
from worker.media.timeline import TimelineEntry
from tests.fixtures.media_generator import generate_test_video, ffprobe_json, stream_types, media_duration


@dataclass
class MockScene:
    """Mock scene for testing."""
    sentence_id: str
    mode: str
    asset_path: Path = None
    pip_config: object = None
    fit_mode: str = "loop"


@dataclass
class MockPipConfig:
    """Mock PIP config for testing."""
    x: float = 0.65
    y: float = 0.65
    width: float = 0.3
    height: float = 0.3
    border_width: int = 2
    border_color_rgb: tuple = (255, 255, 255)

    def to_pixel_coords(self, canvas_width: int, canvas_height: int) -> dict:
        return {
            'x_px': int(self.x * canvas_width),
            'y_px': int(self.y * canvas_height),
            'width_px': int(self.width * canvas_width),
            'height_px': int(self.height * canvas_height),
        }


class TestAssetInfo:
    """Test asset metadata extraction."""

    def test_get_asset_info_missing_file(self):
        """Getting info from missing file raises error."""
        with pytest.raises(FileNotFoundError):
            get_asset_info(Path("nonexistent.jpg"))

    def test_get_asset_info_reports_video_and_audio_streams(self, tmp_path, monkeypatch):
        asset = tmp_path / "insert.mp4"
        asset.write_bytes(b"video")

        monkeypatch.setattr(
            "worker.media.scenes.subprocess.run",
            lambda *args, **kwargs: type(
                "Result",
                (),
                {
                    "stdout": (
                        '{"streams":[{"codec_type":"video","duration":"2.5",'
                        '"width":720,"height":1280},{"codec_type":"audio"}],'
                        '"format":{"duration":"2.5"}}'
                    )
                },
            )(),
        )

        info = get_asset_info(asset)

        assert info.duration_ms == 2500
        assert info.has_video is True
        assert info.has_audio is True

    def test_storyboard_video_requires_both_streams(self):
        missing_audio = AssetInfo(
            Path("silent.mp4"),
            duration_ms=1000,
            width=720,
            height=1280,
            is_video=True,
            has_video=True,
            has_audio=False,
        )
        with pytest.raises(ValueError, match="audio stream"):
            validate_storyboard_video_asset(12, missing_audio)
        validate_storyboard_video_asset(12, missing_audio, require_audio=False)

        missing_video = AssetInfo(
            Path("audio-only.mp4"),
            duration_ms=1000,
            width=0,
            height=0,
            is_video=True,
            has_video=False,
            has_audio=True,
        )
        with pytest.raises(ValueError, match="video stream"):
            validate_storyboard_video_asset(13, missing_video)


class TestRenderScenesLoopContract:
    """Test render_scenes command contract for input looping."""

    def test_render_scenes_emits_stream_loop_before_asset_input(self, tmp_path, monkeypatch):
        """Non-FFmpeg test: JSON scene → RenderRequest → typed Scene → render_scenes emits -stream_loop -1 before short asset's -i and finite -t."""
        from worker.media.scenes import render_scenes
        from worker.media.final_render import RenderRequest, SentenceInput
        from app.projects.scene_schemas import Scene
        from unittest.mock import Mock

        # Create placeholder files
        avatar_video = tmp_path / "avatar.mp4"
        avatar_video.write_bytes(b"fake avatar")
        asset_video = tmp_path / "asset.mp4"
        asset_video.write_bytes(b"fake asset")

        # Step 1: Parse public JSON scene through RenderRequest boundary
        scene_json = {
            "sentence_id": "s1",
            "mode": "fullscreen",
            "asset_path": str(asset_video),
            "fit_mode": "loop"
        }

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/audio/s1.wav", duration_ms=2000),
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(tmp_path / "output.mp4"),
            scenes=[scene_json]
        )

        # Verify: scenes are parsed to typed Scene objects
        assert len(request.scenes) == 1
        assert isinstance(request.scenes[0], Scene), f"Expected Scene object, got {type(request.scenes[0])}"
        assert request.scenes[0].sentence_id == "s1"
        assert request.scenes[0].mode.value == "fullscreen"

        # Patch get_asset_info to return short video
        def mock_get_asset_info(path):
            if "asset" in str(path):
                return AssetInfo(
                    path=path,
                    duration_ms=800,  # Shorter than sentence
                    width=1920,
                    height=1080,
                    is_video=True
                )
            else:
                return AssetInfo(
                    path=path,
                    duration_ms=5000,
                    width=1080,
                    height=1920,
                    is_video=True
                )

        monkeypatch.setattr("worker.media.scenes.get_asset_info", mock_get_asset_info)

        # Patch subprocess.run to capture command
        captured_commands = []
        def mock_subprocess_run(cmd, **kwargs):
            captured_commands.append(cmd)
            mock_result = Mock()
            mock_result.returncode = 0
            mock_result.stderr = ""
            return mock_result

        monkeypatch.setattr("worker.media.scenes.subprocess.run", mock_subprocess_run)

        timeline = [
            TimelineEntry(
                sentence_id="s1",
                start_ms=0,
                end_ms=2000,  # Longer than asset
                duration_ms=2000
            )
        ]

        output_path = tmp_path / "output.mp4"

        # Step 2: Pass typed request.scenes to real render_scenes boundary
        scene_request = SceneRenderRequest(
            avatar_video_path=avatar_video,
            output_path=output_path,
            scenes=request.scenes,  # Typed Scene objects from RenderRequest
            timeline=timeline
        )

        render_scenes(scene_request)

        # Verify command was captured
        assert len(captured_commands) > 0
        cmd = captured_commands[0]

        # Find the asset input position
        asset_input_indices = [i for i, arg in enumerate(cmd) if str(asset_video) in str(arg)]
        assert len(asset_input_indices) > 0, "Asset path not found in command"

        # Find the -i flag before asset
        i_index = None
        for idx in asset_input_indices:
            if idx > 0 and cmd[idx - 1] == "-i":
                i_index = idx - 1
                break

        assert i_index is not None, "Asset -i flag not found"

        # Verify -stream_loop -1 appears immediately before -i
        assert i_index >= 2, "Not enough args before -i"
        assert cmd[i_index - 2] == "-stream_loop", f"Expected -stream_loop before -i, got {cmd[i_index - 2]}"
        assert cmd[i_index - 1] == "-1", f"Expected -1 after -stream_loop, got {cmd[i_index - 1]}"

        # Verify command has finite global -t
        assert "-t" in cmd, "Missing finite duration bound -t"
        t_index = cmd.index("-t")
        t_value = float(cmd[t_index + 1])
        assert t_value > 0, f"Expected positive -t value, got {t_value}"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg not available")
class TestSceneRendering:
    """Test scene rendering integration."""

    def test_render_no_scenes(self, tmp_path):
        """Rendering with no scenes copies avatar video."""
        from worker.media.scenes import render_scenes

        avatar_video = tmp_path / "avatar.mp4"
        generate_test_video(avatar_video, duration_ms=2000, width=1080, height=1920)

        output_path = tmp_path / "output.mp4"
        request = SceneRenderRequest(
            avatar_video_path=avatar_video,
            output_path=output_path,
            scenes=[],
            timeline=[]
        )

        result = render_scenes(request)
        assert result.success
        assert result.output_path.exists()
        # Verify it's a valid video
        probe = ffprobe_json(result.output_path)
        assert "video" in stream_types(probe)

    def test_render_with_pip_scene(self, tmp_path):
        """Render PIP scene."""
        from worker.media.scenes import render_scenes

        avatar_video = tmp_path / "avatar.mp4"
        generate_test_video(avatar_video, duration_ms=3000, width=1080, height=1920, color="blue")

        asset_video = tmp_path / "asset.mp4"
        generate_test_video(asset_video, duration_ms=1500, width=640, height=480, color="red")

        pip_config = MockPipConfig()
        scene = MockScene(
            sentence_id="s1",
            mode="pip",
            asset_path=asset_video,
            pip_config=pip_config,
            fit_mode="loop"
        )

        timeline = [
            TimelineEntry(
                sentence_id="s1",
                start_ms=0,
                end_ms=3000,
                duration_ms=3000
            )
        ]

        output_path = tmp_path / "output_pip.mp4"
        request = SceneRenderRequest(
            avatar_video_path=avatar_video,
            output_path=output_path,
            scenes=[scene],
            timeline=timeline
        )

        result = render_scenes(request)
        assert result.success
        assert result.output_path.exists()
        # Verify it's a valid video
        probe = ffprobe_json(result.output_path)
        assert "video" in stream_types(probe)

    def test_render_with_fullscreen_scene(self, tmp_path):
        """Render fullscreen scene with audio preservation and duration validation."""
        from worker.media.scenes import render_scenes

        avatar_video = tmp_path / "avatar.mp4"
        generate_test_video(
            avatar_video,
            duration_ms=5000,
            width=1080,
            height=1920,
            with_audio=True,
            color="blue",
        )

        background_video = tmp_path / "background.mp4"
        generate_test_video(
            background_video,
            duration_ms=6000,
            width=1920,
            height=1080,
            with_audio=True,
            color="green",
        )

        scene = MockScene(
            sentence_id="s1",
            mode="fullscreen",
            asset_path=background_video,
            fit_mode="trim"
        )

        timeline = [
            TimelineEntry(
                sentence_id="s1",
                start_ms=0,
                end_ms=5000,
                duration_ms=5000
            )
        ]

        output_path = tmp_path / "output_fullscreen.mp4"
        request = SceneRenderRequest(
            avatar_video_path=avatar_video,
            output_path=output_path,
            scenes=[scene],
            timeline=timeline
        )

        result = render_scenes(request)
        assert result.success
        assert result.output_path.exists()

        # Verify output has exactly video+audio streams
        probe = ffprobe_json(result.output_path)
        assert stream_types(probe) == {"video", "audio"}

        # Verify duration is 5.0 seconds within 80ms tolerance
        actual_duration_s = media_duration(probe)
        expected_duration_s = 5.0
        assert abs(actual_duration_s - expected_duration_s) <= 0.08, \
            f"Duration {actual_duration_s}s not within 0.08s of {expected_duration_s}s"

    def test_render_missing_avatar(self):
        """Rendering with missing avatar video returns error."""
        from worker.media.scenes import render_scenes

        request = SceneRenderRequest(
            avatar_video_path=Path("nonexistent.mp4"),
            output_path=Path("output.mp4"),
            scenes=[],
            timeline=[]
        )

        result = render_scenes(request)
        assert not result.success
        assert "not found" in result.error.lower()

    def test_render_fullscreen_image_finite_output(self, tmp_path):
        """RED 1: Fullscreen image must produce finite output matching timeline duration."""
        from worker.media.scenes import render_scenes

        # Generate avatar with audio
        avatar_video = tmp_path / "avatar.mp4"
        generate_test_video(avatar_video, duration_ms=3000, width=1080, height=1920, with_audio=True, color="blue")

        # Generate a static image (PNG) as fullscreen asset
        image_path = tmp_path / "background.png"
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=green:s=1920x1080:d=0.1",
            "-frames:v", "1",
            str(image_path)
        ]
        subprocess.run(cmd, capture_output=True, check=True)

        scene = MockScene(
            sentence_id="s1",
            mode="fullscreen",
            asset_path=image_path,
            fit_mode="loop"
        )

        # Timeline: 2 seconds
        timeline = [
            TimelineEntry(
                sentence_id="s1",
                start_ms=0,
                end_ms=2000,
                duration_ms=2000
            )
        ]

        output_path = tmp_path / "output_fullscreen_image.mp4"
        request = SceneRenderRequest(
            avatar_video_path=avatar_video,
            output_path=output_path,
            scenes=[scene],
            timeline=timeline
        )

        result = render_scenes(request)
        assert result.success, f"Rendering failed: {result.error}"
        assert result.output_path.exists()

        # Verify output has video + preserved avatar audio
        probe = ffprobe_json(result.output_path)
        assert stream_types(probe) == {"video", "audio"}

        # Verify duration is 2.0 seconds within 80ms tolerance
        actual_duration_s = media_duration(probe)
        expected_duration_s = 2.0
        assert abs(actual_duration_s - expected_duration_s) <= 0.08, \
            f"Duration {actual_duration_s}s not within 0.08s of {expected_duration_s}s"

    def test_render_multiple_scenes_honor_timeline_intervals(self, tmp_path):
        """RED 2: Multiple scenes must respect their assigned timeline intervals with color validation."""
        from worker.media.scenes import render_scenes

        # Generate 4-second avatar with audio (blue background)
        avatar_video = tmp_path / "avatar.mp4"
        generate_test_video(avatar_video, duration_ms=4000, width=1080, height=1920, with_audio=True, color="blue")

        # Generate red fullscreen image
        red_image = tmp_path / "red.png"
        cmd_red = ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=red:s=1920x1080:d=0.1", "-frames:v", "1", str(red_image)]
        subprocess.run(cmd_red, capture_output=True, check=True)

        # Generate green fullscreen image
        green_image = tmp_path / "green.png"
        cmd_green = ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=green:s=1920x1080:d=0.1", "-frames:v", "1", str(green_image)]
        subprocess.run(cmd_green, capture_output=True, check=True)

        # Timeline: 4 intervals
        # s1: 0-1000ms (no scene, blue avatar)
        # s2: 1000-2000ms (fullscreen red)
        # s3: 2000-3000ms (fullscreen green)
        # s4: 3000-4000ms (no scene, blue avatar)
        timeline = [
            TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
            TimelineEntry(sentence_id="s2", start_ms=1000, end_ms=2000, duration_ms=1000),
            TimelineEntry(sentence_id="s3", start_ms=2000, end_ms=3000, duration_ms=1000),
            TimelineEntry(sentence_id="s4", start_ms=3000, end_ms=4000, duration_ms=1000),
        ]

        # Only s2 and s3 have scenes
        scene_s2 = MockScene(
            sentence_id="s2",
            mode="fullscreen",
            asset_path=red_image,
            fit_mode="loop"
        )
        scene_s3 = MockScene(
            sentence_id="s3",
            mode="fullscreen",
            asset_path=green_image,
            fit_mode="loop"
        )

        scenes = [scene_s2, scene_s3]

        output_path = tmp_path / "output_multi_scene.mp4"
        request = SceneRenderRequest(
            avatar_video_path=avatar_video,
            output_path=output_path,
            scenes=scenes,
            timeline=timeline
        )

        result = render_scenes(request)
        assert result.success, f"Rendering failed: {result.error}"
        assert result.output_path.exists()

        # Verify output duration matches full timeline (4 seconds ±80ms)
        probe = ffprobe_json(result.output_path)
        actual_duration_s = media_duration(probe)
        expected_duration_s = 4.0
        assert abs(actual_duration_s - expected_duration_s) <= 0.08, \
            f"Duration {actual_duration_s}s not within 0.08s of {expected_duration_s}s"

        # Verify video+audio streams
        assert stream_types(probe) == {"video", "audio"}

        # Extract 1x1 frames at 0.5s, 1.5s, 2.5s, 3.5s and verify dominant color
        # Expected: Blue, Red, Green, Blue
        sample_times = [
            (0.5, "blue", (0, 0, 255)),   # s1: blue avatar
            (1.5, "red", (255, 0, 0)),     # s2: red scene
            (2.5, "green", (0, 255, 0)),   # s3: green scene
            (3.5, "blue", (0, 0, 255)),    # s4: blue avatar
        ]

        for time_s, color_name, expected_rgb in sample_times:
            # Extract 1x1 pixel at center, output raw RGB bytes
            extract_cmd = [
                "ffmpeg",
                "-ss", str(time_s),
                "-i", str(result.output_path),
                "-vframes", "1",
                "-vf", "scale=1:1",
                "-f", "rawvideo",
                "-pix_fmt", "rgb24",
                "-"
            ]
            extract_result = subprocess.run(extract_cmd, capture_output=True)
            assert extract_result.returncode == 0, f"Frame extraction at {time_s}s failed"

            # Parse 3 bytes as RGB
            assert len(extract_result.stdout) == 3, f"Expected 3 bytes, got {len(extract_result.stdout)}"
            r, g, b = extract_result.stdout[0], extract_result.stdout[1], extract_result.stdout[2]

            # Determine dominant channel
            max_channel = max(r, g, b)
            if r == max_channel and r > g + b:
                detected_color = "red"
            elif g == max_channel and g > r + b:
                detected_color = "green"
            elif b == max_channel and b > r + g:
                detected_color = "blue"
            else:
                detected_color = f"ambiguous({r},{g},{b})"

            assert detected_color == color_name, \
                f"At {time_s}s: expected {color_name} but detected {detected_color} (RGB: {r},{g},{b})"

    def test_render_scenes_loops_short_video_real_ffmpeg(self, tmp_path):
        """Real FFmpeg test: short video asset loops correctly over longer sentence, validated by color cycle."""
        from worker.media.scenes import render_scenes

        # Generate 10fps two-color video: red first half (0-0.5s), green second half (0.5-1.0s)
        # Total duration: 1.0 second
        short_video = tmp_path / "short_two_color.mp4"

        # Create red segment (5 frames at 10fps = 0.5s)
        red_segment = tmp_path / "red_segment.mp4"
        cmd_red = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=red:s=320x240:r=10",
            "-t", "0.5",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(red_segment)
        ]
        subprocess.run(cmd_red, capture_output=True, check=True)

        # Create green segment (5 frames at 10fps = 0.5s)
        green_segment = tmp_path / "green_segment.mp4"
        cmd_green = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=green:s=320x240:r=10",
            "-t", "0.5",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(green_segment)
        ]
        subprocess.run(cmd_green, capture_output=True, check=True)

        # Concatenate red + green into 1.0s video
        concat_list = tmp_path / "concat.txt"
        concat_list.write_text(f"file '{red_segment.name}'\nfile '{green_segment.name}'")

        cmd_concat = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c", "copy",
            str(short_video)
        ]
        subprocess.run(cmd_concat, capture_output=True, check=True, cwd=tmp_path)

        # Generate avatar (3s silent)
        avatar_video = tmp_path / "avatar.mp4"
        generate_test_video(avatar_video, duration_ms=3000, width=1080, height=1920, with_audio=False, color="blue")

        # Create fullscreen scene with 1s video over 3s sentence (should loop 3 times)
        scene = MockScene(
            sentence_id="s1",
            mode="fullscreen",
            asset_path=short_video,
            fit_mode="loop"
        )

        timeline = [
            TimelineEntry(
                sentence_id="s1",
                start_ms=0,
                end_ms=3000,
                duration_ms=3000
            )
        ]

        output_path = tmp_path / "output_looped.mp4"
        request = SceneRenderRequest(
            avatar_video_path=avatar_video,
            output_path=output_path,
            scenes=[scene],
            timeline=timeline
        )

        result = render_scenes(request)
        assert result.success, f"Rendering failed: {result.error}"
        assert result.output_path.exists()

        # Sample at multiple times across 3 cycles and verify R/G/R/G/R/G pattern
        # Cycle 1: 0.0-1.0s (R@0.25s, G@0.75s)
        # Cycle 2: 1.0-2.0s (R@1.25s, G@1.75s)
        # Cycle 3: 2.0-3.0s (R@2.25s, G@2.75s)
        sample_times = [
            (0.25, "red"),
            (0.75, "green"),
            (1.25, "red"),
            (1.75, "green"),
            (2.25, "red"),
            (2.75, "green"),
        ]

        for time_s, expected_color in sample_times:
            # Extract 1x1 pixel at center as raw RGB
            extract_cmd = [
                "ffmpeg",
                "-ss", str(time_s),
                "-i", str(result.output_path),
                "-vframes", "1",
                "-vf", "scale=1:1",
                "-f", "rawvideo",
                "-pix_fmt", "rgb24",
                "-"
            ]
            extract_result = subprocess.run(extract_cmd, capture_output=True)
            assert extract_result.returncode == 0, f"Frame extraction at {time_s}s failed"

            # Parse RGB bytes
            assert len(extract_result.stdout) == 3, f"Expected 3 bytes, got {len(extract_result.stdout)}"
            r, g, b = extract_result.stdout[0], extract_result.stdout[1], extract_result.stdout[2]

            # Determine dominant color
            max_channel = max(r, g, b)
            if r == max_channel and r > g + b:
                detected_color = "red"
            elif g == max_channel and g > r + b:
                detected_color = "green"
            elif b == max_channel and b > r + g:
                detected_color = "blue"
            else:
                detected_color = f"ambiguous({r},{g},{b})"

            assert detected_color == expected_color, \
                f"At {time_s}s: expected {expected_color} but detected {detected_color} (RGB: {r},{g},{b})"
