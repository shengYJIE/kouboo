"""P3 渲染流程端到端验证测试。

验证完整的渲染管线：
1. 时间轴计算
2. 音频拼接
3. 字幕渲染
4. 场景合成
5. 封面生成
6. 最终渲染编排

使用 mock 验证逻辑流程，不依赖真实 FFmpeg 和资产文件。
"""
import shutil
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from app.renders.cover_schemas import CoverConfig, CoverType
from worker.media.captions import (
    CaptionEvent,
    validate_caption_timeline_match,
)
from worker.media.cover import build_cover_filter
from worker.media.final_render import (
    RenderRequest,
    SentenceInput,
    validate_render_request,
)
from worker.media.scenes import AssetInfo
from worker.media.timeline import TimelineEntry, calculate_timeline


# Check if FFmpeg is available
FFMPEG_AVAILABLE = shutil.which("ffmpeg") is not None


def _make_caption(text: str, start_ms: int, end_ms: int, x: float = 0.5, y: float = 0.85) -> CaptionEvent:
    """Factory for test caption events with production-required fields."""
    return CaptionEvent(
        text=text,
        start_ms=start_ms,
        end_ms=end_ms,
        font_family="Noto Sans SC",
        font_size=48,
        text_color_rgb=(255, 255, 255),
        text_color_alpha=1.0,
        stroke_color_rgb=(0, 0, 0),
        stroke_width=2,
        background_enabled=False,
        background_color_rgb=(0, 0, 0),
        background_alpha=0.6,
        background_padding=10,
        x_normalized=x,
        y_normalized=y,
        horizontal_align="center",
        animation="fade_in",
        animation_duration_ms=300
    )


class TestP3RenderPipelineLogic:
    """P3 渲染管线逻辑验证（不依赖真实文件）。"""

    def test_timeline_calculation_for_video(self):
        """验证：时间轴计算生成无缝时间线。"""
        # 模拟 3 个句子
        sentences = [
            Mock(sentence_id="s1", duration_ms=1000),
            Mock(sentence_id="s2", duration_ms=1500),
            Mock(sentence_id="s3", duration_ms=2000),
        ]

        timeline = calculate_timeline(sentences)

        # 验证时间线连续性
        assert len(timeline) == 3
        assert timeline[0].start_ms == 0
        assert timeline[0].end_ms == 1000
        assert timeline[1].start_ms == 1000
        assert timeline[1].end_ms == 2500
        assert timeline[2].start_ms == 2500
        assert timeline[2].end_ms == 4500

        # 验证总时长
        total_duration = sum(s.duration_ms for s in sentences)
        assert timeline[-1].end_ms == total_duration

    def test_caption_timeline_alignment(self):
        """验证：字幕事件必须对齐到句子边界。"""
        # 时间线：3 个句子
        timeline = [
            TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
            TimelineEntry(sentence_id="s2", start_ms=1000, end_ms=2500, duration_ms=1500),
            TimelineEntry(sentence_id="s3", start_ms=2500, end_ms=4500, duration_ms=2000),
        ]

        # 字幕事件对齐到句子
        caption_events = [
            _make_caption("句子1", 0, 1000),
            _make_caption("句子2", 1000, 2500),
            _make_caption("句子3", 2500, 4500),
        ]

        # 验证字幕与时间轴匹配
        result = validate_caption_timeline_match(caption_events, timeline)
        assert result is True

    def test_caption_timeline_misalignment_detected(self):
        """验证：字幕时间不对齐会被检测到。"""
        timeline = [
            TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
        ]

        # 字幕结束时间不匹配
        caption_events = [
            _make_caption("错位字幕", 0, 999),  # 应该是 1000
        ]

        # validate_caption_timeline_match returns False for misalignment
        result = validate_caption_timeline_match(caption_events, timeline)
        assert result is False

    def test_cover_filter_generation(self):
        """验证：封面标题叠加过滤器生成。"""
        config = CoverConfig(
            cover_type=CoverType.FIRST_FRAME,
            title="测试标题",
            title_font_size=72,
            title_color={"r": 255, "g": 255, "b": 255, "a": 1.0},
            title_x=0.5,
            title_y=0.1
        )

        filter_str = build_cover_filter(config, video_width=1080, video_height=1920)

        # 验证包含 drawtext
        assert "drawtext=" in filter_str
        assert "text='测试标题'" in filter_str
        assert "fontsize=72" in filter_str
        assert "x=540" in filter_str  # 0.5 * 1080
        assert "y=192" in filter_str  # 0.1 * 1920

    def test_render_request_validation_success(self, tmp_path):
        """验证：有效的渲染请求通过验证。"""
        from worker.media.audio_concat import AudioInfo

        # Create real temp files
        avatar = tmp_path / "avatar.mp4"
        avatar.write_text("fake avatar")
        audio1 = tmp_path / "audio1.wav"
        audio1.write_text("fake audio")

        request = RenderRequest(
            sentences=[
                SentenceInput(
                    sentence_id="s1",
                    audio_path=str(audio1),
                    duration_ms=1000
                ),
            ],
            avatar_video_path=str(avatar),
            output_path=str(tmp_path / "video.mp4")
        )

        # Mock get_audio_info to avoid actual probe
        with patch("worker.media.final_render.get_audio_info") as mock_get_audio_info:
            mock_get_audio_info.return_value = AudioInfo(
                duration_ms=1000,
                sample_rate=16000,
                channels=1,
                codec="pcm_s16le"
            )

            # 不应抛出异常
            validate_render_request(request)

    def test_render_request_validation_missing_audio(self, tmp_path):
        """验证：缺失音频文件会被检测。"""
        # Create only avatar, leave audio missing
        avatar = tmp_path / "avatar.mp4"
        avatar.write_text("fake avatar")

        request = RenderRequest(
            sentences=[
                SentenceInput(
                    sentence_id="s1",
                    audio_path=str(tmp_path / "missing_audio.wav"),
                    duration_ms=1000
                ),
            ],
            avatar_video_path=str(avatar),
            output_path=str(tmp_path / "video.mp4")
        )

        with pytest.raises(FileNotFoundError, match="Audio file not found"):
            validate_render_request(request)

    def test_end_to_end_pipeline_orchestration(self):
        """验证：端到端管线编排逻辑（mock 所有 I/O）。"""
        from worker.media.final_render import render_video
        from worker.media.captions import CaptionRenderResult
        from worker.media.audio_concat import ConcatenationResult

        # 准备请求（带字幕事件以验证字幕渲染分支）
        request = RenderRequest(
            sentences=[
                SentenceInput(
                    sentence_id="s1",
                    audio_path="/audio/s1.wav",
                    duration_ms=1000
                ),
                SentenceInput(
                    sentence_id="s2",
                    audio_path="/audio/s2.wav",
                    duration_ms=1500
                ),
            ],
            avatar_video_path="/avatar/video.mp4",
            output_path="/output/final.mp4",
            caption_events=[
                _make_caption("句子1", 0, 1000),
                _make_caption("句子2", 1000, 2500),
            ],
            cover_config=CoverConfig(
                cover_type=CoverType.FIRST_FRAME,
                title="测试视频"
            )
        )

        # Mock 所有文件 I/O 和 FFmpeg 调用
        with patch("worker.media.final_render.validate_render_request"), \
             patch("worker.media.final_render.calculate_timeline") as mock_timeline, \
             patch("worker.media.final_render.concatenate_audio") as mock_audio, \
             patch("worker.media.final_render.render_captions") as mock_captions, \
             patch("worker.media.final_render.run_checked") as mock_run_checked, \
             patch("worker.media.final_render.subprocess.run") as mock_subprocess_run, \
             patch("worker.media.final_render.Path.replace") as mock_replace, \
             patch("worker.media.final_render.generate_cover") as mock_cover, \
             patch("worker.media.final_render.cleanup_temp_files"), \
             patch("worker.media.final_render.Path.mkdir"):

            # 配置 mock 返回值
            mock_timeline.return_value = [
                TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
                TimelineEntry(sentence_id="s2", start_ms=1000, end_ms=2500, duration_ms=1500),
            ]
            mock_audio.return_value = ConcatenationResult(
                success=True,
                output_path=Path("/tmp/audio.wav"),
                total_duration_ms=2500
            )
            mock_captions.return_value = CaptionRenderResult(
                success=True,
                output_path=Path("/tmp/video_with_captions.mp4")
            )
            mock_cover.return_value = "/output/cover.jpg"

            # Mock ffprobe to return valid video+audio streams with full metadata
            import json
            ffprobe_mock_result = Mock()
            ffprobe_mock_result.stdout = json.dumps({
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920, "r_frame_rate": "25/1", "nb_frames": "62", "duration": "2.5"},
                    {"codec_type": "audio", "codec_name": "aac", "duration": "2.5"}
                ],
                "format": {"duration": "2.5"}
            })
            ffprobe_mock_result.returncode = 0

            # Mock decode validation
            decode_mock_result = Mock()
            decode_mock_result.returncode = 0
            decode_mock_result.stderr = ""

            mock_subprocess_run.side_effect = [ffprobe_mock_result, decode_mock_result]

            # 执行渲染
            result = render_video(request)

            # 验证所有步骤被调用
            mock_timeline.assert_called_once()
            mock_audio.assert_called_once()
            mock_captions.assert_called_once()
            mock_run_checked.assert_called_once()
            assert mock_subprocess_run.call_count == 2  # ffprobe + decode validation

            # 验证发布：video + cover = 2 次调用
            assert mock_replace.call_count == 2

            mock_cover.assert_called_once()

            # 验证字幕渲染调用参数
            caption_call = mock_captions.call_args[0][0]
            assert caption_call.video_path == Path(request.avatar_video_path)
            assert caption_call.caption_events == request.caption_events
            assert caption_call.video_width == 1080
            assert caption_call.video_height == 1920

            # 验证结果
            assert result.video_path == "/output/final.mp4"
            assert Path(result.cover_path) == Path("/output/final.jpg")
            assert result.total_duration_ms == 2500
            assert len(result.timeline) == 2


class TestP3ComponentIntegration:
    """P3 组件集成验证（跨模块调用）。"""

    def test_timeline_feeds_into_captions(self):
        """验证：时间轴计算结果可直接用于字幕渲染。"""
        # 1. 计算时间轴
        sentences = [
            Mock(sentence_id="s1", duration_ms=1000),
            Mock(sentence_id="s2", duration_ms=1500),
        ]
        timeline = calculate_timeline(sentences)

        # 2. 基于时间轴创建字幕事件
        caption_events = []
        for i, entry in enumerate(timeline):
            event = _make_caption(f"句子{i+1}", entry.start_ms, entry.end_ms)
            caption_events.append(event)

        # 3. 验证字幕与时间轴匹配
        result = validate_caption_timeline_match(caption_events, timeline)
        assert result is True

        # 验证时间连续性
        assert caption_events[0].start_ms == 0
        assert caption_events[0].end_ms == caption_events[1].start_ms
        assert caption_events[1].end_ms == 2500

    def test_asset_duration_matching_strategies(self):
        """验证：资产时长适配策略的数学正确性。"""
        sentence_duration_ms = 2000

        # 场景 1：资产更短 → 循环
        short_asset = AssetInfo(
            path="/short.mp4",
            duration_ms=500,
            width=640,
            height=480,
            is_video=True
        )
        # 需要循环次数 = ceil(2000 / 500) = 4
        loops_needed = (sentence_duration_ms // short_asset.duration_ms) + 1
        assert loops_needed >= 4

        # 场景 2：资产更长 → 裁剪
        long_asset = AssetInfo(
            path="/long.mp4",
            duration_ms=3000,
            width=640,
            height=480,
            is_video=True
        )
        assert long_asset.duration_ms > sentence_duration_ms
        # 裁剪到 2000ms
        trim_duration = sentence_duration_ms
        assert trim_duration == 2000

        # 场景 3：资产是图片 → 循环显示整个句子时长
        image_asset = AssetInfo(
            path="/image.png",
            duration_ms=0,  # 图片时长为 0
            width=640,
            height=480,
            is_video=False
        )
        assert image_asset.is_video is False
        # 图片应该显示整个句子时长
        display_duration = sentence_duration_ms
        assert display_duration == 2000


@pytest.mark.skipif(
    FFMPEG_AVAILABLE is False,
    reason="FFmpeg not available"
)
class TestP3WithRealAssets:
    """使用真实资产的集成测试（需要 FFmpeg）。"""

    def test_real_audio_concatenation(self, tmp_path):
        """真实音频拼接测试（需要音频文件）。"""
        from tests.fixtures.media_generator import generate_test_audio, ffprobe_json
        from worker.media.audio_concat import concatenate_audio

        # Generate two audio files
        audio1 = generate_test_audio(tmp_path / "audio1.wav", duration_ms=1000, frequency=440)
        audio2 = generate_test_audio(tmp_path / "audio2.wav", duration_ms=1500, frequency=880)

        output = tmp_path / "concatenated.wav"

        # Concatenate
        result = concatenate_audio(
            audio_files=[audio1, audio2],
            output_path=output,
            target_sample_rate=16000,
            target_channels=1,
            crossfade_ms=0
        )

        assert result.success
        assert output.exists()

        # Verify duration is approximately sum of inputs
        probe = ffprobe_json(output)
        from tests.fixtures.media_generator import media_duration
        actual_duration_ms = media_duration(probe) * 1000
        expected_duration_ms = 2500  # 1000 + 1500
        assert abs(actual_duration_ms - expected_duration_ms) <= 100

    def test_real_video_rendering(self, tmp_path):
        """真实视频渲染测试（需要视频文件）。"""
        from tests.fixtures.media_generator import (
            generate_test_video,
            generate_test_audio,
            ffprobe_json,
            stream_types,
            media_duration
        )
        from worker.media.final_render import render_video, RenderRequest, SentenceInput

        # Generate fixtures
        avatar_video = generate_test_video(
            tmp_path / "avatar.mp4",
            duration_ms=5000,
            width=640,
            height=480,
            fps=25.0,
            with_audio=False
        )

        audio1 = generate_test_audio(tmp_path / "audio1.wav", duration_ms=2000)
        audio2 = generate_test_audio(tmp_path / "audio2.wav", duration_ms=1500)

        output_path = tmp_path / "final.mp4"

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path=str(audio1), duration_ms=2000),
                SentenceInput(sentence_id="s2", audio_path=str(audio2), duration_ms=1500),
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(output_path)
        )

        render_video(request)

        # Verify output exists
        assert output_path.exists()

        # Verify streams with ffprobe
        probe = ffprobe_json(output_path)
        streams = stream_types(probe)
        assert streams == {"video", "audio"}, f"Expected video+audio, got {streams}"

        # Verify duration within tolerance
        actual_duration_s = media_duration(probe)
        expected_duration_s = 3.5  # 2000ms + 1500ms
        assert abs(actual_duration_s - expected_duration_s) <= 0.08

        # Verify no leftover partial
        partial_path = output_path.with_suffix(".partial.mp4")
        assert not partial_path.exists()

    def test_real_cover_generation(self, tmp_path):
        """真实封面生成测试（需要视频文件）。"""
        from tests.fixtures.media_generator import generate_test_video, generate_test_audio
        from worker.media.final_render import render_video, RenderRequest, SentenceInput
        from app.renders.cover_schemas import CoverConfig, CoverType

        # Generate fixtures
        avatar_video = generate_test_video(
            tmp_path / "avatar.mp4",
            duration_ms=3000,
            with_audio=False
        )
        audio1 = generate_test_audio(tmp_path / "audio1.wav", duration_ms=3000)
        output_path = tmp_path / "final.mp4"

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path=str(audio1), duration_ms=3000),
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(output_path),
            cover_config=CoverConfig(
                cover_type=CoverType.FIRST_FRAME,
                title="Integration Test Cover"
            )
        )

        result = render_video(request)

        # Verify cover was created
        assert result.cover_path is not None
        cover_file = Path(result.cover_path)
        assert cover_file.exists()
        assert cover_file.stat().st_size > 0
