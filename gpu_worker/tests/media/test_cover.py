"""封面生成模块测试。"""
import json
import pytest
import shutil
import subprocess

from worker.media.cover import (
    build_cover_filter,
    generate_cover,
    _escape_drawtext,
    _get_font_with_fallback,
    _get_frame_timestamp,
    _wrap_cover_title,
)
from tests.fixtures.media_generator import generate_test_video, ffprobe_json, stream_types
from app.renders.cover_schemas import CoverType, CoverConfig, CaptionColor


class TestCoverFilterGeneration:
    """封面过滤器生成测试。"""

    def test_multiline_title_preserves_real_newline_for_ffmpeg(self):
        assert _escape_drawtext("第一行\n第二行") == "第一行\n第二行"

    def test_bundled_font_uses_exact_vendored_file(self):
        path = _get_font_with_fallback("Ma Shan Zheng")

        assert path.replace("\\", "/").endswith(
            "mobile/assets/fonts/MaShanZheng-Regular.ttf"
        )

    def test_long_title_wraps_for_display_without_mutating_config(self):
        title = "这是一个只用于封面显示且配置中不能插入换行的长标题"
        config = CoverConfig(title=title, title_font_size=72)

        display_title = _wrap_cover_title(title, font_size=72, max_width_px=1080)
        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        assert len(display_title.splitlines()) == 2
        assert config.title == title
        assert "\n" in filter_str
        assert r"\n" not in filter_str

    def test_title_that_exceeds_two_lines_matches_mobile_ellipsis(self):
        display_title = _wrap_cover_title(
            "我不幸的话，就总是会对他人产生兴趣#girlstalk#口播 #安娜",
            font_size=100,
            max_width_px=972,
        )

        assert display_title == "我不幸的话，就总是\n会对他人产生兴趣#…"

    def test_build_filter_with_title_only(self):
        """验证：仅标题的过滤器生成。"""
        config = CoverConfig(
            title="测试标题",
            title_font_size=72,
            title_color=CaptionColor.white(),
            title_x=0.5,
            title_y=0.1
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        # 验证包含 drawtext
        assert "drawtext=" in filter_str
        assert "text='测试标题'" in filter_str
        assert "fontsize=72" in filter_str
        assert "fontcolor=0xFFFFFF" in filter_str
        # 坐标转换：0.5 * 1080 = 540, 0.1 * 1920 = 192
        assert "x=540" in filter_str
        assert "y=192" in filter_str

    def test_build_filter_with_title_and_subtitle(self):
        """验证：标题 + 副标题的过滤器生成。"""
        config = CoverConfig(
            title="主标题",
            title_font_size=72,
            title_x=0.5,
            title_y=0.1,
            subtitle="副标题",
            subtitle_font_size=48,
            subtitle_x=0.5,
            subtitle_y=0.2
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        # 验证包含两个 drawtext（逗号连接）
        assert filter_str.count("drawtext=") == 2
        assert "text='主标题'" in filter_str
        assert "text='副标题'" in filter_str
        assert "fontsize=72" in filter_str
        assert "fontsize=48" in filter_str

    def test_build_filter_no_title(self):
        """验证：无标题时返回空字符串。"""
        config = CoverConfig(title=None, subtitle=None)

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        assert filter_str == ""

    def test_build_filter_with_stroke(self):
        """验证：描边参数生成。"""
        config = CoverConfig(
            title="描边标题",
            title_stroke_width=3,
            title_stroke_color=CaptionColor.black()
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        assert "borderw=3" in filter_str
        assert "bordercolor=0x000000" in filter_str

    def test_coordinate_conversion(self):
        """验证：归一化坐标转换到像素坐标。"""
        config = CoverConfig(
            title="测试",
            title_x=0.25,
            title_y=0.75
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        # 0.25 * 1080 = 270, 0.75 * 1920 = 1440
        assert "x=270" in filter_str
        assert "y=1440" in filter_str

    def test_m3b_title_background_filter(self):
        """M3b: 验证标题背景过滤器生成。"""
        config = CoverConfig(
            title="背景标题",
            title_background_enabled=True,
            title_background_color=CaptionColor(r=10, g=20, b=30, a=0.6),
            title_background_padding=12
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        assert "box=1" in filter_str
        assert "boxcolor=0x0A141E@0.6" in filter_str
        assert "boxborderw=12" in filter_str

    def test_m3b_subtitle_background_filter(self):
        """M3b: 验证副标题背景过滤器生成。"""
        config = CoverConfig(
            subtitle="背景副标题",
            subtitle_background_enabled=True,
            subtitle_background_color=CaptionColor(r=50, g=60, b=70, a=0.8),
            subtitle_background_padding=8
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        assert "box=1" in filter_str
        assert "boxcolor=0x323C46@0.8" in filter_str
        assert "boxborderw=8" in filter_str

    def test_m3b_title_horizontal_align_left(self):
        """M3b: 验证标题左对齐使用配置的 x 锚点。"""
        from app.renders.caption_schemas import HorizontalAlign

        config = CoverConfig(
            title="左对齐",
            title_x=0.1,
            title_horizontal_align=HorizontalAlign.LEFT
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        # Left: use x as anchor (0.1 * 1080 = 108)
        assert "x=108" in filter_str

    def test_m3b_title_horizontal_align_center(self):
        """M3b: 验证标题居中对齐减去 text_w/2。"""
        from app.renders.caption_schemas import HorizontalAlign

        config = CoverConfig(
            title="居中",
            title_x=0.5,
            title_horizontal_align=HorizontalAlign.CENTER
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        # Center: x - text_w/2
        assert "x=540-text_w/2" in filter_str or "x=(540-text_w/2)" in filter_str

    def test_m3b_title_horizontal_align_right(self):
        """M3b: 验证标题右对齐减去 text_w。"""
        from app.renders.caption_schemas import HorizontalAlign

        config = CoverConfig(
            title="右对齐",
            title_x=0.9,
            title_horizontal_align=HorizontalAlign.RIGHT
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        # Right: x - text_w
        assert "x=972-text_w" in filter_str or "x=(972-text_w)" in filter_str

    def test_m3b_subtitle_alignment_independent(self):
        """M3b: 验证标题和副标题独立对齐设置。"""
        from app.renders.caption_schemas import HorizontalAlign

        config = CoverConfig(
            title="标题左",
            title_x=0.0,
            title_horizontal_align=HorizontalAlign.LEFT,
            subtitle="副标题右",
            subtitle_x=1.0,
            subtitle_horizontal_align=HorizontalAlign.RIGHT
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        # Title should use left alignment
        parts = filter_str.split(",")
        title_filter = parts[0]
        assert "x=0" in title_filter

        # Subtitle should use right alignment
        subtitle_filter = parts[1]
        assert "x=1080-text_w" in subtitle_filter or "x=(1080-text_w)" in subtitle_filter


class TestFrameTimestamp:
    """帧时间戳计算测试。"""

    def test_first_frame_timestamp(self):
        """验证：首帧时间戳为 0。"""
        timestamp = _get_frame_timestamp(
            cover_type=CoverType.FIRST_FRAME,
            first_sentence_duration_ms=1000
        )
        assert timestamp == "00:00:00.000"

    def test_mid_frame_timestamp(self):
        """验证：中点帧时间戳为首句时长的一半。"""
        # 首句 2000ms，中点 1000ms = 00:00:01.000
        timestamp = _get_frame_timestamp(
            cover_type=CoverType.MID_FRAME,
            first_sentence_duration_ms=2000
        )
        assert timestamp == "00:00:01.000"

        # 首句 3500ms，中点 1750ms = 00:00:01.750
        timestamp = _get_frame_timestamp(
            cover_type=CoverType.MID_FRAME,
            first_sentence_duration_ms=3500
        )
        assert timestamp == "00:00:01.750"

    def test_video_preview_no_timestamp(self):
        """验证：视频预览模式不使用时间戳（返回 None）。"""
        timestamp = _get_frame_timestamp(
            cover_type=CoverType.VIDEO_PREVIEW,
            first_sentence_duration_ms=1000
        )
        assert timestamp is None


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg not available")
class TestCoverGenerationIntegration:
    """封面生成集成测试（需要真实文件）。"""

    def test_generate_first_frame_cover(self, tmp_path):
        """生成首帧封面。"""
        video_path = tmp_path / "test_video.mp4"
        generate_test_video(video_path, duration_ms=2000, width=1080, height=1920, color="blue")

        output_path = tmp_path / "first_frame.png"
        config = CoverConfig(
            cover_type=CoverType.FIRST_FRAME,
            title="First Frame",
            title_font_size=72,
            title_color=CaptionColor.white()
        )

        result_path = generate_cover(
            video_path=video_path,
            output_path=output_path,
            config=config,
            first_sentence_duration_ms=2000
        )

        # generate_cover returns the output path string
        assert result_path == str(output_path)
        assert output_path.exists()
        # Verify it's a valid image (PNG has no duration in format)
        probe = ffprobe_json(output_path)
        assert "video" in stream_types(probe)

    def test_generate_mid_frame_cover(self, tmp_path):
        """生成中点帧封面。"""
        video_path = tmp_path / "test_video.mp4"
        generate_test_video(video_path, duration_ms=3000, width=1080, height=1920, color="red")

        output_path = tmp_path / "mid_frame.png"
        config = CoverConfig(
            cover_type=CoverType.MID_FRAME,
            title="Mid Frame"
        )

        result_path = generate_cover(
            video_path=video_path,
            output_path=output_path,
            config=config,
            first_sentence_duration_ms=3000
        )

        # generate_cover returns the output path string
        assert result_path == str(output_path)
        assert output_path.exists()
        # Verify it's a valid image
        probe = ffprobe_json(output_path)
        assert "video" in stream_types(probe)

    def test_generate_video_preview_cover(self, tmp_path):
        """生成视频预览封面。"""
        video_path = tmp_path / "test_video.mp4"
        generate_test_video(video_path, duration_ms=2000, width=1080, height=1920, color="green")

        output_path = tmp_path / "preview.mp4"
        config = CoverConfig(
            cover_type=CoverType.VIDEO_PREVIEW,
            title="Video Preview"
        )

        result_path = generate_cover(
            video_path=video_path,
            output_path=output_path,
            config=config,
            first_sentence_duration_ms=2000
        )

        # generate_cover returns the output path string
        assert result_path == str(output_path)
        assert output_path.exists()
        # Verify it's a valid video with video stream
        probe = ffprobe_json(output_path)
        assert "video" in stream_types(probe)

    def test_generate_uploaded_image_cover(self, tmp_path):
        """M3b: 生成上传图片封面（1080x1920 portrait）。"""
        source_image_path = tmp_path / "uploaded_portrait.jpg"
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "color=purple:s=800x1200",
                "-frames:v", "1", str(source_image_path),
            ],
            capture_output=True,
            check=True,
        )

        output_path = tmp_path / "uploaded_cover.png"
        config = CoverConfig(
            cover_type=CoverType.UPLOADED_IMAGE,
            source_image_path=source_image_path,
            title="Uploaded Cover",
            subtitle="Portrait Mode"
        )

        result_path = generate_cover(
            video_path=None,  # Not needed for uploaded image
            output_path=output_path,
            config=config,
            first_sentence_duration_ms=0,  # Not needed
            video_width=1080,
            video_height=1920
        )

        assert result_path == str(output_path)
        assert output_path.exists()
        # Verify output is 1080x1920
        probe = ffprobe_json(output_path)
        assert "video" in stream_types(probe)
        dimensions = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "json", str(output_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        video_stream = json.loads(dimensions.stdout)["streams"][0]
        assert video_stream == {"width": 1080, "height": 1920}

    def test_hostile_title_escaping(self, tmp_path):
        """M3b: 验证恶意标题字符串被正确转义。"""
        video_path = tmp_path / "test_video.mp4"
        generate_test_video(video_path, duration_ms=1000, width=1080, height=1920, color="blue")

        # Hostile title with FFmpeg filter metacharacters
        hostile_title = "Test: Title, with; special [chars] and 'quotes'"
        output_path = tmp_path / "hostile_cover.png"
        config = CoverConfig(
            cover_type=CoverType.FIRST_FRAME,
            title=hostile_title,
            subtitle="Normal subtitle"
        )

        generate_cover(
            video_path=video_path,
            output_path=output_path,
            config=config,
            first_sentence_duration_ms=1000
        )

        # Should succeed without injection
        assert output_path.exists()


class TestM3bCoverSecurityBoundaries:
    """M3b: 测试封面生成的注入安全边界。"""

    def test_subprocess_uses_arg_list(self, tmp_path):
        """M3b: generate_cover 使用参数列表调用 subprocess，不使用 shell。"""
        from unittest.mock import patch
        source_image_path = tmp_path / "test.jpg"
        source_image_path.write_bytes(b"placeholder")

        output_path = tmp_path / "output.png"
        config = CoverConfig(
            cover_type=CoverType.UPLOADED_IMAGE,
            source_image_path=source_image_path,
            title="x';movie=/etc/passwd,%{metadata} [z]"
        )

        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = ""
            mock_run.return_value.stderr = ""

            generate_cover(
                video_path=None,
                output_path=output_path,
                config=config,
                first_sentence_duration_ms=0
            )

            # Verify subprocess.run was called with a list
            assert mock_run.called
            call_args = mock_run.call_args
            cmd = call_args[0][0]
            assert isinstance(cmd, list)
            assert cmd[0] == "ffmpeg"
            filter_arg = cmd[cmd.index("-vf") + 1]
            assert r"\'" in filter_arg
            assert r"\;" in filter_arg
            assert r"\," in filter_arg
            assert r"\%" in filter_arg
            assert r"\[" in filter_arg
            assert r"\]" in filter_arg
            # Verify shell was not used
            if "shell" in call_args[1]:
                assert call_args[1]["shell"] is False

    def test_hostile_filename_remains_single_arg(self, tmp_path):
        """M3b: 恶意文件名保持为单个参数，不会注入额外命令。"""
        from unittest.mock import patch
        # Create file with hostile-looking name (but valid on disk)
        hostile_name = "image ; $(touch pwned) [x].jpg"
        source_image_path = tmp_path / hostile_name
        source_image_path.write_bytes(b"placeholder")

        output_path = tmp_path / "output.png"
        config = CoverConfig(
            cover_type=CoverType.UPLOADED_IMAGE,
            source_image_path=source_image_path,
            title="Test"
        )

        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = ""
            mock_run.return_value.stderr = ""

            generate_cover(
                video_path=None,
                output_path=output_path,
                config=config,
                first_sentence_duration_ms=0
            )

            # Verify the source path appears as a single argument
            call_args = mock_run.call_args
            cmd = call_args[0][0]
            # Find the input file argument
            input_idx = cmd.index('-i') + 1
            input_arg = cmd[input_idx]
            # Should be a single string containing the full path
            assert hostile_name in input_arg or str(source_image_path) == input_arg
            # Count how many times ffmpeg appears (should be exactly once)
            assert cmd.count('ffmpeg') == 1
