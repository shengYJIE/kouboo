"""最终渲染编排模块测试。"""
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from app.renders.cover_schemas import CoverConfig, CoverType
from worker.media.captions import CaptionRenderResult
from worker.media.scenes import SceneRenderResult
from worker.media.final_render import (
    RenderRequest,
    SentenceInput,
    render_video,
    validate_render_request,
)


# Check if FFmpeg is available
FFMPEG_AVAILABLE = shutil.which("ffmpeg") is not None


def _render_mux_command(
    monkeypatch,
    tmp_path,
    *,
    storyboard=False,
    width=1080,
    task_id=None,
    video_duration="1.0",
    audio_duration="1.0",
    video_frames="25",
    validation_commands=None,
):
    import worker.media.final_render as final_render
    from worker.media.audio_concat import ConcatenationResult
    from worker.media.scenes import SceneRenderResult
    from worker.media.storyboard import StoryboardInterval
    from worker.media.timeline import TimelineEntry

    avatar = tmp_path / "avatar.mp4"
    audio = tmp_path / "speech.wav"
    avatar.write_bytes(b"avatar")
    audio.write_bytes(b"audio")
    output = tmp_path / "final.mp4"
    intervals = (
        [StoryboardInterval("speech", 0, 1000, "s1", None, "speech", True, 0)]
        if storyboard
        else None
    )
    request = RenderRequest(
        sentences=[SentenceInput(sentence_id="s1", audio_path=str(audio), duration_ms=1000)],
        avatar_video_path=str(avatar),
        output_path=str(output),
        storyboard=intervals,
        task_id=task_id,
    )
    commands = []

    monkeypatch.setattr(final_render, "validate_render_request", lambda _request: None)
    monkeypatch.setattr(
        final_render,
        "calculate_timeline",
        lambda _sentences: [TimelineEntry("s1", 0, 1000, 1000)],
    )
    monkeypatch.setattr(
        final_render,
        "concatenate_audio",
        lambda **kwargs: ConcatenationResult(True, kwargs["output_path"], 1000),
    )

    def render_storyboard(request):
        request.output_path.write_bytes(b"storyboard")
        return SceneRenderResult(True, request.output_path)

    monkeypatch.setattr(final_render, "render_storyboard", render_storyboard)

    def run_checked(command):
        commands.append(command)
        Path(command[-1]).write_bytes(b"partial")

    monkeypatch.setattr(final_render, "run_checked", run_checked)
    contract = {
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": width,
                "height": 1920,
                "r_frame_rate": "25/1",
                "nb_frames": "25",
                "pix_fmt": "yuv420p",
            },
            {"codec_type": "audio", "codec_name": "aac"},
        ],
        "format": {"duration": "1.0"},
    }
    monkeypatch.setattr(
        final_render,
        "_run_ffprobe",
        lambda *_args, **_kwargs: SimpleNamespace(stdout=json.dumps(contract)),
    )
    final_contract = json.loads(json.dumps(contract))
    final_contract["streams"][0]["width"] = 1080
    final_contract["streams"][0]["duration"] = video_duration
    final_contract["streams"][0]["nb_frames"] = video_frames
    final_contract["streams"][1]["duration"] = audio_duration

    def validate(command, *_args, **_kwargs):
        if validation_commands is not None:
            validation_commands.append(command)
        return SimpleNamespace(
            returncode=0,
            stderr="",
            stdout=json.dumps(final_contract),
        )

    monkeypatch.setattr(
        final_render.subprocess,
        "run",
        validate,
    )

    render_video(request)
    return commands[0]


def test_final_mux_stream_copies_conforming_storyboard_intermediate(monkeypatch, tmp_path):
    command = _render_mux_command(monkeypatch, tmp_path, storyboard=True)

    assert command.count("-i") == 1
    assert command[command.index("-c:v") + 1] == "copy"
    assert command[command.index("-c:a") + 1] == "copy"


def test_final_mux_stream_copies_video_and_replaces_audio_without_storyboard(monkeypatch, tmp_path):
    command = _render_mux_command(monkeypatch, tmp_path)

    assert command.count("-i") == 2
    second_input = command.index("-i", command.index("-i") + 1)
    assert Path(command[second_input + 1]).name == "temp_audio.wav"
    assert command[command.index("-c:v") + 1] == "copy"
    assert command[command.index("-c:a") + 1] == "aac"


def test_final_mux_reencodes_nonconforming_intermediate(monkeypatch, tmp_path):
    command = _render_mux_command(monkeypatch, tmp_path, width=720)

    assert "-vf" in command
    assert command[command.index("-c:v") + 1] == "libx264"


def test_final_render_rejects_av_stream_duration_mismatch(monkeypatch, tmp_path):
    validation_commands = []

    with pytest.raises(RuntimeError, match="stream duration mismatch"):
        _render_mux_command(
            monkeypatch,
            tmp_path,
            storyboard=True,
            video_duration="1.121",
            audio_duration="1.00",
            validation_commands=validation_commands,
        )

    assert any(
        "stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames,duration" in part
        for part in validation_commands[0]
    )


def test_final_render_accepts_exact_av_stream_duration_limit(monkeypatch, tmp_path):
    _render_mux_command(
        monkeypatch,
        tmp_path,
        storyboard=True,
        video_duration="1.12",
        audio_duration="1.00",
    )


def test_final_render_rejects_target_frame_count_mismatch(monkeypatch, tmp_path):
    with pytest.raises(RuntimeError, match="frame count mismatch"):
        _render_mux_command(
            monkeypatch,
            tmp_path,
            storyboard=True,
            video_frames="24",
        )


def test_final_render_rejects_non_finite_av_stream_duration(monkeypatch, tmp_path):
    with pytest.raises(RuntimeError, match="stream duration invalid"):
        _render_mux_command(
            monkeypatch,
            tmp_path,
            storyboard=True,
            video_duration="nan",
            audio_duration="1.00",
        )


def test_media_contract_rejects_invalid_frame_rate(monkeypatch):
    import worker.media.final_render as final_render

    monkeypatch.setattr(
        final_render,
        "_run_ffprobe",
        lambda *_args, **_kwargs: SimpleNamespace(
            stdout=json.dumps(
                {
                    "streams": [
                        {
                            "codec_type": "video",
                            "codec_name": "h264",
                            "width": 1080,
                            "height": 1920,
                            "r_frame_rate": "0/0",
                            "pix_fmt": "yuv420p",
                        },
                        {"codec_type": "audio", "codec_name": "aac"},
                    ],
                    "format": {"duration": "1.0"},
                }
            )
        ),
    )

    assert not final_render._probe_media_contract(
        "input.mp4",
        width=1080,
        height=1920,
        duration_ms=1000,
    )


def test_media_contract_rejects_target_frame_count_mismatch(monkeypatch):
    import worker.media.final_render as final_render

    monkeypatch.setattr(
        final_render,
        "_run_ffprobe",
        lambda *_args, **_kwargs: SimpleNamespace(
            stdout=json.dumps(
                {
                    "streams": [
                        {
                            "codec_type": "video",
                            "codec_name": "h264",
                            "width": 1080,
                            "height": 1920,
                            "r_frame_rate": "25/1",
                            "nb_frames": "24",
                            "pix_fmt": "yuv420p",
                        },
                        {"codec_type": "audio", "codec_name": "aac"},
                    ],
                    "format": {"duration": "1.0"},
                }
            )
        ),
    )

    assert not final_render._probe_media_contract(
        "input.mp4",
        width=1080,
        height=1920,
        duration_ms=1000,
    )


def test_final_render_logs_caption_and_finalize_timings(monkeypatch, tmp_path, caplog):
    caplog.set_level("INFO")
    import worker.media.final_render as final_render

    clock = iter(range(1000))
    monkeypatch.setattr(
        final_render,
        "time",
        SimpleNamespace(monotonic=lambda: next(clock)),
        raising=False,
    )

    _render_mux_command(monkeypatch, tmp_path, task_id=7)

    messages = [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("generation_timing ")
    ]
    assert {message.split(" stage=", 1)[1].split(" ", 1)[0] for message in messages} == {
        "captions",
        "finalize_validate",
    }
    assert all("task_id=7" in message and "duration_ms=" in message for message in messages)


class TestRenderRequest:
    """渲染请求 schema 测试。"""

    def test_minimal_request(self):
        """验证：最小化渲染请求。"""
        request = RenderRequest(
            sentences=[
                SentenceInput(
                    sentence_id="s1",
                    audio_path="/audio/s1.wav",
                    duration_ms=1000
                ),
            ],
            avatar_video_path="/avatar/video.mp4",
            output_path="/output/final.mp4"
        )
        assert len(request.sentences) == 1
        assert request.avatar_video_path == "/avatar/video.mp4"
        assert request.output_path == "/output/final.mp4"
        assert request.cover_config is None

    def test_request_with_cover(self):
        """验证：带封面配置的请求。"""
        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/a.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4",
            cover_config=CoverConfig(
                cover_type=CoverType.FIRST_FRAME,
                title="测试视频"
            )
        )
        assert request.cover_config is not None
        assert request.cover_config.title == "测试视频"

    def test_multiple_sentences(self):
        """验证：多句渲染请求。"""
        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/a1.wav", duration_ms=1000),
                SentenceInput(sentence_id="s2", audio_path="/a2.wav", duration_ms=1500),
                SentenceInput(sentence_id="s3", audio_path="/a3.wav", duration_ms=2000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4"
        )
        assert len(request.sentences) == 3
        total_duration = sum(s.duration_ms for s in request.sentences)
        assert total_duration == 4500

    def test_empty_sentences_validation(self):
        """验证：空句子列表应该被拒绝。"""
        with pytest.raises(ValueError, match="at least 1 item"):
            RenderRequest(
                sentences=[],
                avatar_video_path="/avatar.mp4",
                output_path="/output.mp4"
            )


class TestRenderValidation:
    """渲染请求验证测试。"""

    def test_validation_success(self):
        """验证：有效请求通过验证。"""
        from worker.media.audio_concat import AudioInfo

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/audio.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4"
        )

        with patch("worker.media.final_render.Path") as mock_path, \
             patch("worker.media.final_render.get_audio_info") as mock_get_audio_info:
            mock_instance = Mock()
            mock_instance.exists.return_value = True
            mock_path.return_value = mock_instance

            # Mock audio probe to return matching duration
            mock_get_audio_info.return_value = AudioInfo(
                duration_ms=1000,
                sample_rate=16000,
                channels=1,
                codec="pcm_s16le"
            )

            # 不应抛出异常
            validate_render_request(request)

    def test_validation_rejects_duration_above_ten_minutes(self):
        """RED 5: Total requested sentence duration above 600,000 ms is rejected before FFmpeg work."""
        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/audio1.wav", duration_ms=300000),
                SentenceInput(sentence_id="s2", audio_path="/audio2.wav", duration_ms=300001),  # Total: 600,001 ms
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4"
        )

        with patch("worker.media.final_render.Path") as mock_path:
            mock_instance = Mock()
            mock_instance.exists.return_value = True
            mock_path.return_value = mock_instance

            # Should reject before any FFmpeg work
            with pytest.raises(ValueError, match="exceeds maximum.*600000"):
                validate_render_request(request)

    def test_validation_accepts_duration_at_ten_minute_boundary(self):
        """Boundary case: exactly 600,000 ms (10 minutes) is allowed."""
        from worker.media.audio_concat import AudioInfo

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/audio1.wav", duration_ms=300000),
                SentenceInput(sentence_id="s2", audio_path="/audio2.wav", duration_ms=300000),  # Total: 600,000 ms
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4"
        )

        with patch("worker.media.final_render.Path") as mock_path, \
             patch("worker.media.final_render.get_audio_info") as mock_get_audio_info:
            mock_instance = Mock()
            mock_instance.exists.return_value = True
            mock_path.return_value = mock_instance

            # Mock audio probe to return matching durations
            mock_get_audio_info.return_value = AudioInfo(
                duration_ms=300000,
                sample_rate=16000,
                channels=1,
                codec="pcm_s16le"
            )

            # Should not raise exception
            validate_render_request(request)

    def test_validation_rejects_nonconforming_canvas(self):
        """RED 6: Canvas dimensions other than 1080x1920 are rejected before FFmpeg."""
        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/audio.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4",
            canvas_width=1920,  # Wrong dimensions
            canvas_height=1080
        )

        with patch("worker.media.final_render.Path") as mock_path:
            mock_instance = Mock()
            mock_instance.exists.return_value = True
            mock_path.return_value = mock_instance

            # Should reject before any FFmpeg work
            with pytest.raises(ValueError, match="do not match production contract"):
                validate_render_request(request)

    def test_validation_missing_audio(self):
        """验证：缺失音频文件被检测。"""
        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/missing.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4"
        )

        with patch("worker.media.final_render.Path") as mock_path:
            # Mock Path 对象，avatar 存在，audio 不存在
            def path_side_effect(path_str):
                mock_instance = Mock()
                mock_instance.exists.return_value = "avatar" in str(path_str)
                return mock_instance

            mock_path.side_effect = path_side_effect

            with pytest.raises(FileNotFoundError, match="Audio file not found"):
                validate_render_request(request)

    def test_validation_missing_avatar(self):
        """验证：缺失数字人视频被检测。"""
        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/audio.wav", duration_ms=1000),
            ],
            avatar_video_path="/missing_avatar.mp4",
            output_path="/output.mp4"
        )

        with patch("worker.media.final_render.Path") as mock_path:
            # Mock Path 对象，audio 存在，avatar 不存在
            def path_side_effect(path_str):
                mock_instance = Mock()
                mock_instance.exists.return_value = "audio" in str(path_str) and "avatar" not in str(path_str)
                return mock_instance

            mock_path.side_effect = path_side_effect

            with pytest.raises(FileNotFoundError, match="Avatar video not found"):
                validate_render_request(request)


class TestRenderPipelineOrchestration:
    """渲染流水线编排测试。"""

    def test_actual_audio_limit_regression_rejects_before_concatenation(self, tmp_path):
        """RED: render_video must reject if actual cumulative audio duration > 600,000ms BEFORE calling concatenate_audio."""
        from worker.media.audio_concat import AudioInfo
        import worker.media.final_render as final_render

        # Create placeholder files
        avatar_video = tmp_path / "avatar.mp4"
        audio1 = tmp_path / "audio1.wav"
        audio2 = tmp_path / "audio2.wav"
        avatar_video.write_bytes(b"avatar")
        audio1.write_bytes(b"audio1")
        audio2.write_bytes(b"audio2")

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path=str(audio1), duration_ms=200000),
                SentenceInput(sentence_id="s2", audio_path=str(audio2), duration_ms=200000),  # Declared: 400,000ms
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(tmp_path / "output.mp4")
        )

        actual_audio = [
            AudioInfo(duration_ms=350000, sample_rate=16000, channels=1, codec="pcm_s16le"),
            AudioInfo(duration_ms=260000, sample_rate=16000, channels=1, codec="pcm_s16le"),
        ]
        with patch.object(final_render, "get_audio_info", side_effect=actual_audio) as mock_probe, \
             patch.object(final_render, "concatenate_audio") as mock_concatenate, \
             patch.object(final_render, "run_checked") as mock_run_checked:
            with pytest.raises(ValueError, match="Actual.*audio duration.*exceeds maximum.*600000"):
                render_video(request)

        assert mock_probe.call_count == 2
        mock_concatenate.assert_not_called()
        mock_run_checked.assert_not_called()

    def test_audio_failure_stops_before_mux(self, monkeypatch, tmp_path):
        from worker.media.audio_concat import ConcatenationResult
        from worker.media.timeline import TimelineEntry
        import worker.media.final_render as final_render

        request = RenderRequest(
            sentences=[SentenceInput(sentence_id="s1", audio_path="/a.wav", duration_ms=1000)],
            avatar_video_path="/avatar.mp4",
            output_path=str(tmp_path / "nested" / "final.mp4"),
        )
        monkeypatch.setattr(final_render, "validate_render_request", lambda request: None)
        monkeypatch.setattr(
            final_render,
            "calculate_timeline",
            lambda sentences: [TimelineEntry("s1", 0, 1000, 1000)],
        )

        def fail_audio(**kwargs):
            assert kwargs["output_path"].parent.exists()
            assert kwargs["crossfade_ms"] == 0
            kwargs["output_path"].write_bytes(b"partial audio")
            return ConcatenationResult(success=False, error="concat failed")

        monkeypatch.setattr(final_render, "concatenate_audio", fail_audio)
        monkeypatch.setattr(
            final_render,
            "run_checked",
            lambda command: pytest.fail("mux must not run after audio failure"),
        )

        with pytest.raises(RuntimeError, match="Audio concatenation failed: concat failed"):
            render_video(request)

        assert not (tmp_path / "nested" / "temp_audio.wav").exists()

    @patch("worker.media.final_render.validate_render_request")
    @patch("worker.media.final_render.calculate_timeline")
    @patch("worker.media.final_render.concatenate_audio")
    @patch("worker.media.final_render.render_captions")
    @patch("worker.media.final_render.render_scenes")
    @patch("worker.media.final_render.generate_cover")
    @patch("worker.media.final_render.cleanup_temp_files")
    @patch("worker.media.final_render.run_checked")
    @patch("worker.media.final_render.subprocess.run")
    @patch("worker.media.final_render.Path.replace")
    def test_full_pipeline_execution(
        self,
        mock_replace,
        mock_subprocess_run,
        mock_run_checked,
        mock_cleanup,
        mock_cover,
        mock_scenes,
        mock_captions,
        mock_audio,
        mock_timeline,
        mock_validate
    ):
        """验证：完整流水线按顺序执行所有步骤。"""
        from worker.media.timeline import TimelineEntry
        from worker.media.captions import CaptionEvent
        from worker.media.audio_concat import ConcatenationResult

        # 准备请求（包含字幕）
        caption_events = [
            CaptionEvent(
                text="句子1",
                start_ms=0,
                end_ms=1000,
                font_family="NotoSansSC",
                font_size=48,
                text_color_rgb=(255, 255, 255),
                text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0),
                stroke_width=2,
                background_enabled=False,
                background_color_rgb=(0, 0, 0),
                background_alpha=0.8,
                background_padding=10,
                x_normalized=0.5,
                y_normalized=0.85,
                horizontal_align="center",
                animation="none",
                animation_duration_ms=0
            ),
        ]

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/a1.wav", duration_ms=1000),
                SentenceInput(sentence_id="s2", audio_path="/a2.wav", duration_ms=1500),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output/final.mp4",
            caption_events=caption_events,
            cover_config=CoverConfig(
                cover_type=CoverType.FIRST_FRAME,
                title="测试"
            )
        )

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
            output_path=Path("/tmp/with_captions.mp4")
        )
        mock_scenes.return_value = SceneRenderResult(
            success=True,
            output_path=Path("/tmp/with_scenes.mp4")
        )
        mock_cover.return_value = "/output/cover.jpg"

        # Mock ffprobe to return valid video+audio streams with full metadata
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

        # 验证调用顺序
        mock_validate.assert_called_once()
        mock_timeline.assert_called_once()
        mock_audio.assert_called_once()
        mock_captions.assert_called_once()  # 有字幕事件时应调用
        mock_run_checked.assert_called_once()  # 验证 ffmpeg mux 调用
        assert mock_subprocess_run.call_count == 2  # ffprobe validation + decode validation

        # 验证原子替换：video + cover = 2 次调用
        assert mock_replace.call_count == 2
        # 第一次调用：发布视频 (final.partial.mp4 -> final.mp4)
        first_call = mock_replace.call_args_list[0]
        assert str(first_call[0][0]).endswith("final.mp4")
        # 第二次调用：发布封面 (cover.partial.jpg -> cover.jpg)
        second_call = mock_replace.call_args_list[1]
        assert second_call.args[0] == Path("/output/final.jpg")

        mock_cover.assert_called_once()
        mock_cleanup.assert_called_once()

        # 验证结果
        assert result.video_path == "/output/final.mp4"
        assert Path(result.cover_path) == Path("/output/final.jpg")
        assert result.total_duration_ms == 2500
        assert len(result.timeline) == 2

    @patch("worker.media.final_render.validate_render_request")
    @patch("worker.media.final_render.calculate_timeline")
    @patch("worker.media.final_render.concatenate_audio")
    @patch("worker.media.final_render.render_captions")
    @patch("worker.media.final_render.render_scenes")
    @patch("worker.media.final_render.run_checked")
    @patch("worker.media.final_render.subprocess.run")
    @patch("worker.media.final_render.Path.replace")
    def test_pipeline_without_cover(
        self,
        mock_replace,
        mock_subprocess_run,
        mock_run_checked,
        mock_scenes,
        mock_captions,
        mock_audio,
        mock_timeline,
        mock_validate
    ):
        """验证：无封面配置时跳过封面生成，duration 来自音频而非时间轴。"""
        from worker.media.timeline import TimelineEntry
        from worker.media.audio_concat import ConcatenationResult

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/a.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4",
            cover_config=None  # 无封面
        )

        # 时间轴说是 1000ms
        mock_timeline.return_value = [
            TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
        ]
        # 但实际音频拼接结果是 1050ms（编码误差）
        mock_audio.return_value = ConcatenationResult(
            success=True,
            output_path=Path("/tmp/audio.wav"),
            total_duration_ms=1050  # 实际音频时长
        )
        mock_captions.return_value = CaptionRenderResult(
            success=True,
            output_path=Path("/tmp/with_captions.mp4")
        )
        mock_scenes.return_value = SceneRenderResult(
            success=True,
            output_path=Path("/tmp/with_scenes.mp4")
        )

        # Mock ffprobe to return valid video+audio streams with metadata
        ffprobe_mock_result = Mock()
        ffprobe_mock_result.stdout = json.dumps({
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920, "r_frame_rate": "25/1", "nb_frames": "26", "duration": "1.05"},
                {"codec_type": "audio", "codec_name": "aac", "duration": "1.05"}
            ],
            "format": {"duration": "1.05"}
        })
        ffprobe_mock_result.returncode = 0

        # Mock decode validation
        decode_mock_result = Mock()
        decode_mock_result.returncode = 0
        decode_mock_result.stderr = ""

        mock_subprocess_run.side_effect = [ffprobe_mock_result, decode_mock_result]

        result = render_video(request)

        # 验证封面路径为 None
        assert result.cover_path is None
        # 验证：结果返回实际音频时长，不是时间轴预期值
        assert result.total_duration_ms == 1050

    @patch("worker.media.final_render.validate_render_request")
    @patch("worker.media.final_render.calculate_timeline")
    @patch("worker.media.final_render.concatenate_audio")
    @patch("worker.media.final_render.render_captions")
    @patch("worker.media.final_render.cleanup_temp_files")
    def test_caption_rendering_failure_raises_and_cleans_up(
        self,
        mock_cleanup,
        mock_captions,
        mock_audio,
        mock_timeline,
        mock_validate
    ):
        """验证：字幕渲染失败时抛出异常并执行清理。"""
        from worker.media.timeline import TimelineEntry
        from worker.media.captions import CaptionEvent, CaptionRenderResult
        from worker.media.audio_concat import ConcatenationResult

        # 准备带字幕事件的请求
        caption_events = [
            CaptionEvent(
                text="测试字幕",
                start_ms=0,
                end_ms=1000,
                font_family="NotoSansSC",
                font_size=48,
                text_color_rgb=(255, 255, 255),
                text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0),
                stroke_width=2,
                background_enabled=False,
                background_color_rgb=(0, 0, 0),
                background_alpha=0.8,
                background_padding=10,
                x_normalized=0.5,
                y_normalized=0.85,
                horizontal_align="center",
                animation="none",
                animation_duration_ms=0
            ),
        ]

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/a.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4",
            caption_events=caption_events
        )

        # 配置 mock：字幕渲染失败
        mock_timeline.return_value = [
            TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
        ]
        mock_audio.return_value = ConcatenationResult(
            success=True,
            output_path=Path("/tmp/audio.wav"),
            total_duration_ms=1000
        )
        mock_captions.return_value = CaptionRenderResult(
            success=False,
            error="subtitle encoder failed"
        )

        # 验证：字幕失败时抛出 RuntimeError
        with pytest.raises(RuntimeError, match="Caption rendering failed: subtitle encoder failed"):
            render_video(request)

        # 验证清理被调用
        mock_cleanup.assert_called_once()

    @patch("worker.media.final_render.validate_render_request")
    @patch("worker.media.final_render.calculate_timeline")
    @patch("worker.media.final_render.concatenate_audio")
    @patch("worker.media.final_render.render_captions")
    @patch("worker.media.final_render.render_scenes")
    @patch("worker.media.final_render.run_checked")
    @patch("worker.media.final_render.subprocess.run")
    @patch("worker.media.final_render.Path.replace")
    def test_scene_rendering_success(
        self,
        mock_replace,
        mock_subprocess_run,
        mock_run_checked,
        mock_scenes,
        mock_captions,
        mock_audio,
        mock_timeline,
        mock_validate
    ):
        """验证：场景渲染成功时使用返回的 output_path 作为 mux 输入。"""
        from worker.media.timeline import TimelineEntry
        from worker.media.audio_concat import ConcatenationResult
        from worker.media.scenes import SceneRenderResult

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/a.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4",
            scenes=[{"sentence_id": "s1", "mode": "pip", "asset_path": "/asset.mp4", "fit_mode": "loop"}],
            canvas_width=1080,
            canvas_height=1920
        )

        mock_timeline.return_value = [
            TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
        ]
        mock_audio.return_value = ConcatenationResult(
            success=True,
            output_path=Path("/tmp/audio.wav"),
            total_duration_ms=1000
        )
        mock_captions.return_value = CaptionRenderResult(
            success=True,
            output_path=Path("/tmp/with_captions.mp4")
        )

        # Scene rendering succeeds and returns a specific output path
        scene_output = Path("/tmp/scene_rendered.mp4")
        mock_scenes.return_value = SceneRenderResult(
            success=True,
            output_path=scene_output
        )

        # Mock ffprobe with full metadata
        ffprobe_mock = Mock()
        ffprobe_mock.stdout = json.dumps({
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920, "r_frame_rate": "25/1", "nb_frames": "25", "duration": "1.0"},
                {"codec_type": "audio", "codec_name": "aac", "duration": "1.0"}
            ],
            "format": {"duration": "1.0"}
        })
        ffprobe_mock.returncode = 0

        # Mock decode validation
        decode_mock = Mock()
        decode_mock.returncode = 0
        decode_mock.stderr = ""

        mock_subprocess_run.side_effect = [ffprobe_mock, decode_mock]

        render_video(request)

        # 验证：render_scenes 被调用，参数包含 avatar_video_path, scenes, timeline, canvas
        mock_scenes.assert_called_once()
        call_args = mock_scenes.call_args[0][0]  # SceneRenderRequest
        assert call_args.avatar_video_path == Path(request.avatar_video_path)
        assert call_args.scenes == request.scenes
        assert call_args.timeline == mock_timeline.return_value
        assert call_args.canvas_width == 1080
        assert call_args.canvas_height == 1920

        # 验证：mux 使用 scene_result.output_path，不是假设的临时路径
        mock_run_checked.assert_called_once()
        mux_cmd = mock_run_checked.call_args[0][0]
        # Verify explicit audio mapping: -map 0:v:0 and -map 1:a:0
        assert "-map" in mux_cmd
        assert "0:v:0" in mux_cmd, "Missing explicit video mapping -map 0:v:0"
        assert "1:a:0" in mux_cmd, "Missing explicit audio mapping -map 1:a:0"
        video_filter = mux_cmd[mux_cmd.index("-vf") + 1]
        assert "tpad=stop_mode=clone:stop_duration=1" in video_filter
        # 第一个 -i 参数后的值应该是 scene_output
        i_index = mux_cmd.index("-i")
        assert Path(mux_cmd[i_index + 1]) == scene_output, \
            f"Expected {scene_output} as first input, got {mux_cmd[i_index + 1]}"

    @patch("worker.media.final_render.validate_render_request")
    @patch("worker.media.final_render.calculate_timeline")
    @patch("worker.media.final_render.concatenate_audio")
    @patch("worker.media.final_render.render_captions")
    @patch("worker.media.final_render.render_scenes")
    @patch("worker.media.final_render.run_checked")
    @patch("worker.media.final_render.subprocess.run")
    @patch("worker.media.final_render.Path.replace")
    def test_scenes_before_captions_layer_order(
        self,
        mock_replace,
        mock_subprocess_run,
        mock_run_checked,
        mock_scenes,
        mock_captions,
        mock_audio,
        mock_timeline,
        mock_validate
    ):
        """RED 3: render_scenes receives avatar, render_captions receives scene output.

        This enforces layer order: avatar -> scenes -> captions (top layer).
        """
        from worker.media.timeline import TimelineEntry
        from worker.media.audio_concat import ConcatenationResult
        from worker.media.scenes import SceneRenderResult
        from worker.media.captions import CaptionEvent, CaptionRenderResult

        caption_events = [
            CaptionEvent(
                text="Test",
                start_ms=0,
                end_ms=1000,
                font_family="NotoSansSC",
                font_size=48,
                text_color_rgb=(255, 255, 255),
                text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0),
                stroke_width=2,
                background_enabled=False,
                background_color_rgb=(0, 0, 0),
                background_alpha=0.8,
                background_padding=10,
                x_normalized=0.5,
                y_normalized=0.85,
                horizontal_align="center",
                animation="none",
                animation_duration_ms=0
            ),
        ]

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/a.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4",
            caption_events=caption_events,
            scenes=[{"sentence_id": "s1", "mode": "fullscreen", "asset_path": "/bg.jpg", "fit_mode": "loop"}],
        )

        mock_timeline.return_value = [
            TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
        ]
        mock_audio.return_value = ConcatenationResult(
            success=True,
            output_path=Path("/tmp/audio.wav"),
            total_duration_ms=1000
        )

        # Scenes render first (on avatar), output to temp path
        scene_output = Path("/tmp/with_scenes.mp4")
        mock_scenes.return_value = SceneRenderResult(
            success=True,
            output_path=scene_output
        )

        # Captions render second (on scene output), output to another temp path
        caption_output = Path("/tmp/with_captions.mp4")
        mock_captions.return_value = CaptionRenderResult(
            success=True,
            output_path=caption_output
        )

        # Mock ffprobe for validation
        ffprobe_mock = Mock()
        ffprobe_mock.stdout = json.dumps({
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920, "r_frame_rate": "25/1", "nb_frames": "25", "duration": "1.0"},
                {"codec_type": "audio", "codec_name": "aac", "duration": "1.0"}
            ],
            "format": {"duration": "1.0"}
        })
        ffprobe_mock.returncode = 0

        # Mock decode validation
        decode_mock = Mock()
        decode_mock.returncode = 0
        decode_mock.stderr = ""

        mock_subprocess_run.side_effect = [ffprobe_mock, decode_mock]

        render_video(request)

        # Verify call order and inputs:
        # 1. render_scenes receives original avatar (NOT captions output)
        mock_scenes.assert_called_once()
        scene_req = mock_scenes.call_args[0][0]
        assert scene_req.avatar_video_path == Path(request.avatar_video_path), \
            "render_scenes must receive original avatar as input"

        # 2. render_captions receives scene output (NOT original avatar)
        mock_captions.assert_called_once()
        caption_req = mock_captions.call_args[0][0]
        assert caption_req.video_path == scene_output, \
            "render_captions must receive scene output as input, not original avatar"

        # 3. Final mux receives caption output
        mock_run_checked.assert_called_once()
        mux_cmd = mock_run_checked.call_args[0][0]
        i_index = mux_cmd.index("-i")
        assert Path(mux_cmd[i_index + 1]) == caption_output, \
            "Final mux must receive caption output as input"

        # Verify explicit mapping and finite duration bound
        assert "-map" in mux_cmd
        assert "0:v:0" in mux_cmd, "Missing explicit video mapping"
        assert "1:a:0" in mux_cmd, "Missing explicit audio mapping"
        assert "-t" in mux_cmd, "Missing finite duration bound -t"

    @patch("worker.media.final_render.validate_render_request")
    @patch("worker.media.final_render.calculate_timeline")
    @patch("worker.media.final_render.concatenate_audio")
    @patch("worker.media.final_render.render_captions")
    @patch("worker.media.final_render.render_scenes")
    @patch("worker.media.final_render.run_checked")
    @patch("worker.media.final_render.cleanup_temp_files")
    def test_scene_rendering_failure_stops_pipeline(
        self,
        mock_cleanup,
        mock_run_checked,
        mock_scenes,
        mock_captions,
        mock_audio,
        mock_timeline,
        mock_validate
    ):
        """验证：场景渲染失败时抛出异常，阻止 mux/probe/publish。"""
        from worker.media.timeline import TimelineEntry
        from worker.media.audio_concat import ConcatenationResult
        from worker.media.scenes import SceneRenderResult

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/a.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4",
            scenes=[{"sentence_id": "s1", "mode": "fullscreen", "asset_path": "/asset.jpg", "fit_mode": "loop"}]
        )

        mock_timeline.return_value = [
            TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
        ]
        mock_audio.return_value = ConcatenationResult(
            success=True,
            output_path=Path("/tmp/audio.wav"),
            total_duration_ms=1000
        )
        mock_captions.return_value = "/avatar.mp4"

        # Scene rendering fails
        mock_scenes.return_value = SceneRenderResult(
            success=False,
            error="scene composition failed"
        )

        # 验证：抛出 RuntimeError，包含 error 信息
        with pytest.raises(RuntimeError, match="Scene rendering failed: scene composition failed"):
            render_video(request)

        # 验证 run_checked (mux) 未被调用
        mock_run_checked.assert_not_called()

        # 验证清理被调用
        mock_cleanup.assert_called_once()

    @patch("worker.media.final_render.validate_render_request")
    @patch("worker.media.final_render.calculate_timeline")
    @patch("worker.media.final_render.concatenate_audio")
    @patch("worker.media.final_render.render_captions")
    @patch("worker.media.final_render.render_scenes")
    @patch("worker.media.final_render.run_checked")
    @patch("worker.media.final_render.cleanup_temp_files")
    def test_scene_rendering_success_with_none_output_rejected(
        self,
        mock_cleanup,
        mock_run_checked,
        mock_scenes,
        mock_captions,
        mock_audio,
        mock_timeline,
        mock_validate
    ):
        """验证：场景渲染返回 success=True 但 output_path=None 时被拒绝。"""
        from worker.media.timeline import TimelineEntry
        from worker.media.audio_concat import ConcatenationResult
        from worker.media.scenes import SceneRenderResult

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path="/a.wav", duration_ms=1000),
            ],
            avatar_video_path="/avatar.mp4",
            output_path="/output.mp4",
            scenes=[{"sentence_id": "s1", "mode": "fullscreen", "asset_path": "/asset.jpg", "fit_mode": "loop"}]
        )

        mock_timeline.return_value = [
            TimelineEntry(sentence_id="s1", start_ms=0, end_ms=1000, duration_ms=1000),
        ]
        mock_audio.return_value = ConcatenationResult(
            success=True,
            output_path=Path("/tmp/audio.wav"),
            total_duration_ms=1000
        )
        mock_captions.return_value = "/avatar.mp4"

        # Scene rendering returns success but None output_path
        mock_scenes.return_value = SceneRenderResult(
            success=True,
            output_path=None
        )

        # 验证：抛出 RuntimeError
        with pytest.raises(RuntimeError, match="output_path is None"):
            render_video(request)

        # 验证 run_checked (mux) 未被调用
        mock_run_checked.assert_not_called()

        # 验证清理被调用
        mock_cleanup.assert_called_once()

    def test_pre_existing_video_rejected(self, tmp_path):
        """验证：最终视频路径已存在时拒绝渲染，不覆盖用户文件。"""
        from worker.media.audio_concat import AudioInfo

        avatar_video = tmp_path / "avatar.mp4"
        audio1 = tmp_path / "audio1.wav"
        avatar_video.write_bytes(b"avatar")
        audio1.write_bytes(b"audio")
        output_path = tmp_path / "final.mp4"

        # 预先创建最终输出文件
        output_path.write_text("pre-existing user content")

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path=str(audio1), duration_ms=2000),
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(output_path)
        )

        # Mock get_audio_info to avoid actual probe
        with patch("worker.media.final_render.get_audio_info") as mock_get_audio_info:
            mock_get_audio_info.return_value = AudioInfo(
                duration_ms=2000,
                sample_rate=16000,
                channels=1,
                codec="pcm_s16le"
            )

            # 验证：抛出 FileExistsError
            with pytest.raises(FileExistsError, match="Output video already exists"):
                render_video(request)

        # 验证：原内容未被修改
        assert output_path.read_text() == "pre-existing user content"

    def test_pre_existing_cover_rejected(self, tmp_path):
        """验证：最终封面路径已存在时拒绝渲染，不覆盖用户文件。"""
        from worker.media.audio_concat import AudioInfo

        avatar_video = tmp_path / "avatar.mp4"
        audio1 = tmp_path / "audio1.wav"
        avatar_video.write_bytes(b"avatar")
        audio1.write_bytes(b"audio")
        output_path = tmp_path / "final.mp4"
        cover_path = output_path.with_suffix(".jpg")

        # 预先创建封面文件
        cover_path.write_text("pre-existing cover content")

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path=str(audio1), duration_ms=2000),
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(output_path),
            cover_config=CoverConfig(
                cover_type=CoverType.FIRST_FRAME,
                title="Test"
            )
        )

        # Mock get_audio_info to avoid actual probe
        with patch("worker.media.final_render.get_audio_info") as mock_get_audio_info:
            mock_get_audio_info.return_value = AudioInfo(
                duration_ms=2000,
                sample_rate=16000,
                channels=1,
                codec="pcm_s16le"
            )

            # 验证：抛出 FileExistsError
            with pytest.raises(FileExistsError, match="Output cover already exists"):
                render_video(request)

        # 验证：原封面内容未被修改
        assert cover_path.read_text() == "pre-existing cover content"
        # 验证：视频也不存在（没有部分完成）
        assert not output_path.exists()

    def test_cover_publish_failure_removes_published_video(self, monkeypatch, tmp_path):
        """封面发布失败时回删本次已发布的视频和所有 partial。"""
        from types import SimpleNamespace
        from worker.media.audio_concat import ConcatenationResult, AudioInfo
        from worker.media.timeline import TimelineEntry
        import worker.media.final_render as final_render

        avatar_video = tmp_path / "avatar.mp4"
        audio1 = tmp_path / "audio.wav"
        avatar_video.write_bytes(b"avatar")
        audio1.write_bytes(b"audio")
        output_path = tmp_path / "final.mp4"

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path=str(audio1), duration_ms=2000),
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(output_path),
            cover_config=CoverConfig(
                cover_type=CoverType.FIRST_FRAME,
                title="Test Cover"
            )
        )

        # Mock get_audio_info to avoid actual probe
        monkeypatch.setattr(
            final_render,
            "get_audio_info",
            lambda path: AudioInfo(duration_ms=2000, sample_rate=16000, channels=1, codec="pcm_s16le")
        )

        monkeypatch.setattr(
            final_render,
            "calculate_timeline",
            lambda sentences: [TimelineEntry("s1", 0, 2000, 2000)],
        )
        monkeypatch.setattr(
            final_render,
            "concatenate_audio",
            lambda **kwargs: ConcatenationResult(
                success=True,
                output_path=kwargs["output_path"],
                total_duration_ms=2000,
            ),
        )

        def fake_mux(command):
            Path(command[-1]).write_bytes(b"video")

        def fake_cover(**kwargs):
            Path(kwargs["output_path"]).write_bytes(b"cover")
            return kwargs["output_path"]

        monkeypatch.setattr(final_render, "run_checked", fake_mux)

        call_count = [0]
        def fake_subprocess_run(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                # First call: ffprobe with full metadata
                return SimpleNamespace(
                    stdout='{"streams": [{"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920, "r_frame_rate": "25/1", "nb_frames": "50", "duration": "2.0"}, {"codec_type": "audio", "codec_name": "aac", "duration": "2.0"}], "format": {"duration": "2.0"}}',
                    returncode=0
                )
            else:
                # Second call: decode validation
                return SimpleNamespace(
                    returncode=0,
                    stderr=""
                )

        monkeypatch.setattr(final_render.subprocess, "run", fake_subprocess_run)
        monkeypatch.setattr(final_render, "generate_cover", fake_cover)

        original_replace = Path.replace

        def fail_cover_publish(self, target):
            if self == output_path.with_suffix(".partial.jpg"):
                raise OSError("Simulated cover publication failure")
            return original_replace(self, target)

        with patch.object(Path, "replace", fail_cover_publish):
            with pytest.raises(OSError, match="Simulated cover publication failure"):
                render_video(request)

        assert not output_path.exists()
        assert not output_path.with_suffix(".jpg").exists()
        assert not output_path.with_suffix(".partial.mp4").exists()
        assert not output_path.with_suffix(".partial.jpg").exists()

    @pytest.mark.parametrize("cancel_after", ["audio", "mux"])
    def test_cancellation_stops_at_render_stage_boundary(
        self, cancel_after, monkeypatch, tmp_path
    ):
        """Cancellation after one stage prevents the next expensive stage."""
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        from worker.media.audio_concat import AudioInfo, ConcatenationResult
        from worker.media.timeline import TimelineEntry
        import worker.media.final_render as final_render

        avatar = tmp_path / "avatar.mp4"
        audio = tmp_path / "audio.wav"
        avatar.write_bytes(b"avatar")
        audio.write_bytes(b"audio")
        output = tmp_path / "final.mp4"
        partial = output.with_suffix(".partial.mp4")
        request = RenderRequest(
            sentences=[
                SentenceInput(
                    sentence_id="s1", audio_path=str(audio), duration_ms=2000
                )
            ],
            avatar_video_path=str(avatar),
            output_path=str(output),
            scenes=(
                [
                    {
                        "sentence_id": "s1",
                        "mode": "fullscreen",
                        "asset_path": "/asset.jpg",
                        "fit_mode": "loop",
                    }
                ]
                if cancel_after == "audio"
                else []
            ),
        )
        reached = {"audio": False, "mux": False}

        monkeypatch.setattr(
            final_render,
            "get_audio_info",
            lambda _: AudioInfo(
                duration_ms=2000,
                sample_rate=16000,
                channels=1,
                codec="pcm_s16le",
            ),
        )
        monkeypatch.setattr(
            final_render,
            "calculate_timeline",
            lambda _: [TimelineEntry("s1", 0, 2000, 2000)],
        )

        def concatenate(**kwargs):
            reached["audio"] = True
            return ConcatenationResult(
                success=True,
                output_path=kwargs["output_path"],
                total_duration_ms=2000,
            )

        def mux(command):
            Path(command[-1]).write_bytes(b"video")
            reached["mux"] = True

        monkeypatch.setattr(final_render, "concatenate_audio", concatenate)
        monkeypatch.setattr(
            final_render,
            "render_scenes",
            lambda _: pytest.fail("scene render started after cancellation"),
        )
        monkeypatch.setattr(final_render, "run_checked", mux)
        monkeypatch.setattr(
            final_render.subprocess,
            "run",
            lambda *_args, **_kwargs: pytest.fail(
                "media validation started after cancellation"
            ),
        )

        with pytest.raises(LipsyncCancelled, match="Task cancelled"):
            render_video(request, cancel_check=lambda: reached[cancel_after])

        assert not output.exists()
        assert not partial.exists()


@pytest.mark.skipif(
    FFMPEG_AVAILABLE is False,
    reason="FFmpeg not available"
)
class TestRenderIntegration:
    """端到端渲染集成测试（需要 FFmpeg）。"""

    def test_render_with_audio_mux_and_validation(self, tmp_path):
        """RED 4: Final output must normalize nonconforming input to production contract.

        Input: 640x480@30fps (nonconforming)
        Output must be: 1080x1920@25fps, h264, aac, video+audio only, finite duration, fully decodable
        """
        from tests.fixtures.media_generator import generate_test_audio

        # Generate deliberately nonconforming 640x480@30fps avatar
        avatar_video = tmp_path / "avatar_640x480.mp4"
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=640x480:d=2.5:r=30",  # 30fps, not 25
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-an",
            str(avatar_video)
        ]
        subprocess.run(cmd, capture_output=True, check=True)

        audio1 = generate_test_audio(tmp_path / "audio1.wav", duration_ms=1000)
        audio2 = generate_test_audio(tmp_path / "audio2.wav", duration_ms=1500)

        output_path = tmp_path / "final.mp4"

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path=str(audio1), duration_ms=1000),
                SentenceInput(sentence_id="s2", audio_path=str(audio2), duration_ms=1500),
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(output_path)
        )

        # Execute render
        render_video(request)

        # Verify output exists
        assert output_path.exists(), "Output video was not created"

        # Probe with detailed metadata
        probe_cmd = [
            "ffprobe",
            "-v", "error",
            "-of", "json",
            "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate:format=duration",
            str(output_path)
        ]
        probe_result = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
        probe = json.loads(probe_result.stdout)

        # Must have exactly video and audio streams, no other streams
        streams = probe.get("streams", [])
        stream_types_set = {s.get("codec_type") for s in streams}
        assert stream_types_set == {"video", "audio"}, f"Expected only video+audio, got {stream_types_set}"

        # Find video and audio streams
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
        assert video_stream is not None, "No video stream found"
        assert audio_stream is not None, "No audio stream found"

        # Assert video dimensions are 1080x1920
        assert video_stream.get("width") == 1080, f"Expected width 1080, got {video_stream.get('width')}"
        assert video_stream.get("height") == 1920, f"Expected height 1920, got {video_stream.get('height')}"

        # Assert video codec is h264
        assert video_stream.get("codec_name") == "h264", f"Expected h264, got {video_stream.get('codec_name')}"

        # Assert audio codec is aac
        assert audio_stream.get("codec_name") == "aac", f"Expected aac, got {audio_stream.get('codec_name')}"

        # Assert frame rate is exactly 25 fps
        r_frame_rate = video_stream.get("r_frame_rate", "")
        if "/" in r_frame_rate:
            num, den = r_frame_rate.split("/")
            fps = float(num) / float(den)
        else:
            fps = float(r_frame_rate)
        assert abs(fps - 25.0) < 0.01, f"Expected 25fps, got {fps}"

        # Assert duration matches concatenated speech within 80ms
        actual_duration_s = float(probe.get("format", {}).get("duration", 0))
        expected_duration_s = 2.5  # 1000ms + 1500ms
        assert abs(actual_duration_s - expected_duration_s) <= 0.08, \
            f"Duration {actual_duration_s}s not within 0.08s of {expected_duration_s}s"

        # Assert output fully decodes with FFmpeg
        decode_cmd = ["ffmpeg", "-v", "error", "-i", str(output_path), "-f", "null", "-"]
        decode_result = subprocess.run(decode_cmd, capture_output=True, text=True)
        assert decode_result.returncode == 0, f"Output failed to decode: {decode_result.stderr}"
        assert not decode_result.stderr.strip(), f"Decode produced errors: {decode_result.stderr}"

        # Verify no leftover partial file
        partial_path = output_path.with_suffix(".partial.mp4")
        assert not partial_path.exists(), "Partial file was not cleaned up"

    def test_render_with_cover_generation(self, tmp_path):
        """验证：带封面配置时生成非空封面文件。"""
        from tests.fixtures.media_generator import generate_test_video, generate_test_audio

        avatar_video = generate_test_video(tmp_path / "avatar.mp4", duration_ms=2000, with_audio=False)
        audio1 = generate_test_audio(tmp_path / "audio1.wav", duration_ms=2000)
        output_path = tmp_path / "final.mp4"

        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path=str(audio1), duration_ms=2000),
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(output_path),
            cover_config=CoverConfig(
                cover_type=CoverType.FIRST_FRAME,
                title="Test Cover"
            )
        )

        result = render_video(request)

        # Verify cover was generated
        assert result.cover_path is not None, "Cover path was not set"
        cover_file = Path(result.cover_path)
        assert cover_file.exists(), f"Cover file not found: {result.cover_path}"
        assert cover_file.stat().st_size > 0, "Cover file is empty"

    def test_render_atomic_partial_on_failure(self, tmp_path):
        """验证：渲染失败时不留下部分完成的输出文件。"""
        from tests.fixtures.media_generator import generate_test_video, generate_test_audio

        avatar_video = generate_test_video(tmp_path / "avatar.mp4", duration_ms=1000, with_audio=False)
        audio1 = generate_test_audio(tmp_path / "audio1.wav", duration_ms=1000)
        output_path = tmp_path / "final.mp4"

        # Create a request that will fail (invalid cover config or similar)
        request = RenderRequest(
            sentences=[
                SentenceInput(sentence_id="s1", audio_path=str(audio1), duration_ms=1000),
            ],
            avatar_video_path=str(avatar_video),
            output_path=str(output_path)
        )

        # Patch a step to force failure
        with patch("worker.media.final_render.generate_cover") as mock_cover:
            mock_cover.side_effect = RuntimeError("Simulated cover failure")

            request.cover_config = CoverConfig(cover_type=CoverType.FIRST_FRAME, title="Test")

            with pytest.raises(RuntimeError, match="Simulated cover failure"):
                render_video(request)

        # Verify no output or partial files left behind
        assert not output_path.exists(), "Output file should not exist after failure"
        partial_path = output_path.with_suffix(".partial.mp4")
        assert not partial_path.exists(), "Partial file should not exist after failure"
