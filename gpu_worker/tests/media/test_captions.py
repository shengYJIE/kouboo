"""
Caption rendering tests.

Requirements from implementation plan:
1. Sentence switching events must exactly match Sentence start/end
2. Missing fonts must use deterministic fallback and log warning
3. M3b: ASS rendering with bold/italic/underline/shadow, all animations, injection safety
"""

import pytest
import shutil
import subprocess
from types import SimpleNamespace
from pathlib import Path
from worker.media.captions import (
    CaptionEvent,
    CaptionRenderRequest,
    caption_display_width,
    split_caption_phrases,
    validate_caption_timeline_match,
)
from worker.generation import _caption_events


def test_phrase_split_preserves_meaningful_latin_spaces():
    assert split_caption_phrases("First sentence。") == ["First sentence"]


def test_caption_phrases_split_on_punctuation_without_rendering_it():
    assert split_caption_phrases("你好，我是xm。很高兴认识你！") == [
        "你好",
        "我是xm",
        "很高兴认识你",
    ]


def test_caption_phrases_use_unicode_display_width_and_never_wrap():
    phrases = split_caption_phrases(
        "中文中文中文中文abcdef",
        max_display_width=8,
    )

    assert all("\n" not in phrase for phrase in phrases)
    assert all(caption_display_width(phrase) <= 8 for phrase in phrases)


def test_caption_times_are_weighted_and_cover_sentence_exactly():
    events = _caption_events(["你，abcdefgh。"], [900])

    assert [(event.start_ms, event.end_ms, event.text) for event in events] == [
        (0, 180, "你"),
        (180, 900, "abcdefgh"),
    ]


@pytest.mark.parametrize(
    ("raw_size", "expected"),
    [
        (28, 72),
        ("invalid", 72),
        (96, 96),
        (121, 120),
    ],
)
def test_caption_font_size_normalizes_legacy_and_invalid_values(raw_size, expected):
    event = _caption_events(
        ["正常字幕。"],
        [1000],
        {"font_size": raw_size},
    )[0]

    assert event.font_size == expected


from worker.media.timeline import calculate_timeline
from tests.fixtures.media_generator import generate_test_video, ffprobe_json, stream_types
from dataclasses import dataclass


@dataclass
class SentenceAudio:
    """Mock sentence audio for testing."""
    sentence_id: str
    duration_ms: int


class TestCaptionEvent:
    """Test caption event data structure."""

    def test_caption_event_duration(self):
        """Caption event calculates duration correctly."""
        event = CaptionEvent(
            start_ms=1000,
            end_ms=3500,
            text="Test caption",
            font_family="Noto Sans SC",
            font_size=48,
            text_color_rgb=(255, 255, 255),
            text_color_alpha=1.0,
            stroke_color_rgb=(0, 0, 0),
            stroke_width=2,
            background_enabled=False,
            background_color_rgb=(0, 0, 0),
            background_alpha=0.0,
            background_padding=0,
            x_normalized=0.5,
            y_normalized=0.85,
            horizontal_align="center",
            animation="fade_in",
            animation_duration_ms=300
        )

        assert event.duration_ms == 2500

    def test_caption_event_m3b_defaults(self):
        """M3b: Caption event has backward-compatible defaults for new fields."""
        event = CaptionEvent(
            start_ms=0,
            end_ms=1000,
            text="Test",
            font_family="Arial",
            font_size=48,
            text_color_rgb=(255, 255, 255),
            text_color_alpha=1.0,
            stroke_color_rgb=(0, 0, 0),
            stroke_width=2,
            background_enabled=False,
            background_color_rgb=(0, 0, 0),
            background_alpha=0.0,
            background_padding=0,
            x_normalized=0.5,
            y_normalized=0.85,
            horizontal_align="center",
            animation="none",
            animation_duration_ms=0
        )

        assert event.bold is False
        assert event.italic is False
        assert event.underline is False
        assert event.shadow_enabled is False
        assert event.shadow_color_rgb == (0, 0, 0)
        assert event.shadow_offset == 3
        assert event.shadow_alpha == 1.0  # M3b: shadow alpha default

    def test_phrase_split_is_bounded_to_one_safe_line(self):
        phrases = split_caption_phrases(
            "这是一个特别长的中文口播字幕，需要安全地一行一行显示并且绝对不能超过手机屏幕之外。",
            max_display_width=24,
        )

        assert len(phrases) >= 2
        assert all("\n" not in phrase for phrase in phrases)
        assert all(caption_display_width(phrase) <= 24 for phrase in phrases)


class TestTimelineValidation:
    """Test caption timeline validation against sentence boundaries."""

    def test_valid_timeline_match(self):
        """Captions aligned to sentence boundaries pass validation."""
        # Create timeline
        sentences = [
            SentenceAudio(sentence_id="s1", duration_ms=2000),
            SentenceAudio(sentence_id="s2", duration_ms=1500),
            SentenceAudio(sentence_id="s3", duration_ms=1000),
        ]
        timeline = calculate_timeline(sentences)

        # Create caption events matching timeline
        caption_events = [
            CaptionEvent(
                start_ms=0, end_ms=2000,  # Matches s1
                text="First", font_family="Arial", font_size=48,
                text_color_rgb=(255, 255, 255), text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0), stroke_width=2,
                background_enabled=True, background_color_rgb=(0, 0, 0),
                background_alpha=0.7, background_padding=10,
                x_normalized=0.5, y_normalized=0.85,
                horizontal_align="center", animation="none",
                animation_duration_ms=0
            ),
            CaptionEvent(
                start_ms=2000, end_ms=3500,  # Matches s2
                text="Second", font_family="Arial", font_size=48,
                text_color_rgb=(255, 255, 255), text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0), stroke_width=2,
                background_enabled=False, background_color_rgb=(0, 0, 0),
                background_alpha=0.0, background_padding=0,
                x_normalized=0.5, y_normalized=0.85,
                horizontal_align="center", animation="none",
                animation_duration_ms=0
            ),
            CaptionEvent(
                start_ms=3500, end_ms=4500,  # Matches s3
                text="Third", font_family="Arial", font_size=48,
                text_color_rgb=(255, 255, 255), text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0), stroke_width=2,
                background_enabled=False, background_color_rgb=(0, 0, 0),
                background_alpha=0.0, background_padding=0,
                x_normalized=0.5, y_normalized=0.85,
                horizontal_align="center", animation="none",
                animation_duration_ms=0
            ),
        ]

        # Should validate successfully
        assert validate_caption_timeline_match(caption_events, timeline)

    def test_invalid_timeline_start(self, caplog):
        """Captions not aligned to sentence start fail validation."""
        import logging
        caplog.set_level(logging.ERROR)

        sentences = [
            SentenceAudio(sentence_id="s1", duration_ms=2000),
        ]
        timeline = calculate_timeline(sentences)

        caption_events = [
            CaptionEvent(
                start_ms=500,  # NOT a sentence boundary!
                end_ms=2000,
                text="Misaligned", font_family="Arial", font_size=48,
                text_color_rgb=(255, 255, 255), text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0), stroke_width=2,
                background_enabled=False, background_color_rgb=(0, 0, 0),
                background_alpha=0.0, background_padding=0,
                x_normalized=0.5, y_normalized=0.85,
                horizontal_align="center", animation="none",
                animation_duration_ms=0
            ),
        ]

        assert not validate_caption_timeline_match(caption_events, timeline)
        assert any("timeline entry starts" in record.message for record in caplog.records)

    def test_invalid_timeline_end(self, caplog):
        """Captions not aligned to sentence end fail validation."""
        import logging
        caplog.set_level(logging.ERROR)

        sentences = [
            SentenceAudio(sentence_id="s1", duration_ms=2000),
        ]
        timeline = calculate_timeline(sentences)

        caption_events = [
            CaptionEvent(
                start_ms=0,
                end_ms=1500,  # NOT a sentence boundary!
                text="Misaligned", font_family="Arial", font_size=48,
                text_color_rgb=(255, 255, 255), text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0), stroke_width=2,
                background_enabled=False, background_color_rgb=(0, 0, 0),
                background_alpha=0.0, background_padding=0,
                x_normalized=0.5, y_normalized=0.85,
                horizontal_align="center", animation="none",
                animation_duration_ms=0
            ),
        ]

        assert not validate_caption_timeline_match(caption_events, timeline)

    def test_one_caption_spanning_two_sentences_rejected(self, caplog):
        """M3b: One caption event spanning two adjacent sentence entries must be rejected."""
        import logging
        caplog.set_level(logging.ERROR)

        sentences = [
            SentenceAudio(sentence_id="s1", duration_ms=1000),
            SentenceAudio(sentence_id="s2", duration_ms=1000),
        ]
        timeline = calculate_timeline(sentences)

        # Single caption spanning both sentences (0-2000ms)
        caption_events = [
            CaptionEvent(
                start_ms=0,
                end_ms=2000,  # Spans s1 (0-1000) and s2 (1000-2000)
                text="Spanning two sentences", font_family="Arial", font_size=48,
                text_color_rgb=(255, 255, 255), text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0), stroke_width=2,
                background_enabled=False, background_color_rgb=(0, 0, 0),
                background_alpha=0.0, background_padding=0,
                x_normalized=0.5, y_normalized=0.85,
                horizontal_align="center", animation="none",
                animation_duration_ms=0
            ),
        ]

        # Must reject: one caption, two sentence entries
        assert not validate_caption_timeline_match(caption_events, timeline)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg not available")
class TestCaptionRendering:
    """Test caption rendering integration (requires ffmpeg)."""

    def test_render_no_captions(self, tmp_path):
        """Rendering with no captions just copies video."""
        from worker.media.captions import render_captions

        video_path = tmp_path / "test_video.mp4"
        generate_test_video(video_path, duration_ms=1000, width=1080, height=1920)

        output_path = tmp_path / "output.mp4"
        request = CaptionRenderRequest(
            video_path=video_path,
            output_path=output_path,
            caption_events=[],
            video_width=1080,
            video_height=1920
        )

        result = render_captions(request)
        assert result.success
        assert result.output_path.exists()
        # Verify it's a valid video
        probe = ffprobe_json(result.output_path)
        assert "video" in stream_types(probe)

    def test_render_with_styled_captions_and_slide_animation(self, tmp_path):
        """M3b: Render caption with bold text and slide_up animation."""
        from worker.media.captions import render_captions

        video_path = tmp_path / "test_video.mp4"
        generate_test_video(video_path, duration_ms=2000, width=1080, height=1920)

        caption_events = [
            CaptionEvent(
                start_ms=0, end_ms=2000,
                text="Styled caption", font_family="Arial", font_size=48,
                text_color_rgb=(255, 255, 255), text_color_alpha=1.0,
                stroke_color_rgb=(0, 0, 0), stroke_width=2,
                background_enabled=False, background_color_rgb=(0, 0, 0),
                background_alpha=0.0, background_padding=0,
                x_normalized=0.5, y_normalized=0.85,
                horizontal_align="center", animation="slide_up",
                animation_duration_ms=300,
                bold=True
            ),
        ]

        output_path = tmp_path / "output_styled.mp4"
        request = CaptionRenderRequest(
            video_path=video_path,
            output_path=output_path,
            caption_events=caption_events,
            video_width=1080,
            video_height=1920
        )

        result = render_captions(request)
        assert result.success
        assert result.output_path.exists()
        # Verify it's a valid video
        probe = ffprobe_json(result.output_path)
        assert "video" in stream_types(probe)

    def test_render_missing_video(self):
        """Rendering missing video file returns error."""
        from worker.media.captions import render_captions

        request = CaptionRenderRequest(
            video_path=Path("nonexistent.mp4"),
            output_path=Path("output.mp4"),
            caption_events=[],
            video_width=1080,
            video_height=1920
        )

        result = render_captions(request)
        assert not result.success
        assert "not found" in result.error.lower()


class TestM3bASSRendering:
    """M3b: Test ASS subtitle rendering with animations and text escaping."""

    @staticmethod
    def _event(**overrides):
        values = {
            "start_ms": 0,
            "end_ms": 1000,
            "text": "Test",
            "font_family": "Arial",
            "font_size": 48,
            "text_color_rgb": (255, 255, 255),
            "text_color_alpha": 1.0,
            "stroke_color_rgb": (0, 0, 0),
            "stroke_width": 2,
            "background_enabled": False,
            "background_color_rgb": (0, 0, 0),
            "background_alpha": 0.0,
            "background_padding": 0,
            "x_normalized": 0.5,
            "y_normalized": 0.85,
            "horizontal_align": "center",
            "animation": "none",
            "animation_duration_ms": 0,
        }
        values.update(overrides)
        return CaptionEvent(**values)

    def test_caption_render_uses_fast_h264_contract(self, tmp_path, monkeypatch):
        from worker.media import captions

        video_path = tmp_path / "input.mp4"
        video_path.write_bytes(b"video")
        commands = []

        def run(command, **_kwargs):
            commands.append(command)
            return SimpleNamespace(returncode=0, stderr="")

        monkeypatch.setattr(subprocess, "run", run)

        result = captions.render_captions(
            CaptionRenderRequest(
                video_path=video_path,
                output_path=tmp_path / "output.mp4",
                caption_events=[self._event()],
                video_width=1080,
                video_height=1920,
            )
        )

        assert result.success
        command = commands[0]
        assert command[command.index("-c:v") + 1] == "libx264"
        assert command[command.index("-preset") + 1] == "veryfast"
        assert command[command.index("-crf") + 1] == "23"
        assert command[command.index("-pix_fmt") + 1] == "yuv420p"
        assert command[command.index("-c:a") + 1] == "copy"
        assert "fontsdir=" in command[command.index("-vf") + 1]

    def test_dynamic_caption_has_contiguous_enter_stable_exit_windows(self):
        from worker.media.captions import _caption_phase_windows

        event = self._event(
            end_ms=1000,
            animation="bounce",
            animation_duration_ms=280,
            exit_animation="zoom_out",
            exit_animation_duration_ms=180,
        )

        assert _caption_phase_windows(event) == [
            ("enter", 0, 280),
            ("stable", 280, 820),
            ("exit", 820, 1000),
        ]

    def test_short_caption_shrinks_motion_and_reserves_readable_stable_time(self):
        from worker.media.captions import _caption_phase_windows

        event = self._event(
            end_ms=300,
            animation="bounce",
            animation_duration_ms=280,
            exit_animation="zoom_out",
            exit_animation_duration_ms=180,
        )

        windows = _caption_phase_windows(event)
        assert windows[0][1] == event.start_ms
        assert windows[-1][2] == event.end_ms
        assert all(start < end for _, start, end in windows)
        assert all(left[2] == right[1] for left, right in zip(windows, windows[1:]))
        assert next(end - start for phase, start, end in windows if phase == "stable") >= 100

    @pytest.mark.parametrize(
        ("animation", "exit_animation", "expected"),
        [
            ("fade_in", "fade_out", r"\fad("),
            ("bounce", "zoom_out", r"\fscx70"),
            ("rise", "float_up", r"\move("),
            ("zoom", "zoom_out", r"\fscx60"),
            ("slide_left", "slide_left", r"\move("),
            ("float_up", "float_up", r"\move("),
        ],
    )
    def test_dynamic_entry_motion_uses_only_trusted_ass_tags(
        self, animation, exit_animation, expected
    ):
        from worker.media.captions import _build_ass_dialogue

        dialogue = _build_ass_dialogue(
            self._event(
                animation=animation,
                animation_duration_ms=250,
                exit_animation=exit_animation,
                exit_animation_duration_ms=180,
            ),
            1080,
            1920,
            phase="enter",
            start_ms=0,
            end_ms=250,
        )

        assert expected in dialogue

    def test_background_and_foreground_use_identical_phase_boundaries(self, tmp_path):
        from worker.media.captions import _create_ass_file

        event = self._event(
            text=r"safe {\b1}\N text",
            background_enabled=True,
            background_alpha=0.8,
            background_padding=12,
            animation="bounce",
            animation_duration_ms=280,
            exit_animation="zoom_out",
            exit_animation_duration_ms=180,
        )
        ass_path = _create_ass_file([event], 1080, 1920, tmp_path)
        try:
            dialogue_lines = [
                line
                for line in ass_path.read_text("utf-8").splitlines()
                if line.startswith("Dialogue:")
            ]
        finally:
            ass_path.unlink(missing_ok=True)

        assert len(dialogue_lines) == 6
        background_bounds = [tuple(line.split(",")[1:3]) for line in dialogue_lines[::2]]
        foreground_bounds = [tuple(line.split(",")[1:3]) for line in dialogue_lines[1::2]]
        assert background_bounds == foreground_bounds
        assert all(r"\{" in line and r"\}" in line for line in dialogue_lines)

    def test_consecutive_dynamic_events_never_overlap(self):
        from worker.media.captions import _caption_phase_windows

        first = self._event(
            end_ms=300,
            animation="bounce",
            animation_duration_ms=280,
            exit_animation="zoom_out",
            exit_animation_duration_ms=180,
        )
        second = self._event(
            start_ms=300,
            end_ms=600,
            animation="rise",
            animation_duration_ms=260,
            exit_animation="float_up",
            exit_animation_duration_ms=220,
        )

        assert _caption_phase_windows(first)[-1][2] <= _caption_phase_windows(second)[0][1]

    def test_ass_never_emits_zero_length_dialogue(self, tmp_path):
        from worker.media.captions import _create_ass_file

        event = self._event(
            end_ms=15,
            animation="bounce",
            animation_duration_ms=280,
            exit_animation="zoom_out",
            exit_animation_duration_ms=180,
        )
        ass_path = _create_ass_file([event], 1080, 1920, tmp_path)
        try:
            dialogue_lines = [
                line
                for line in ass_path.read_text("utf-8").splitlines()
                if line.startswith("Dialogue:")
            ]
        finally:
            ass_path.unlink(missing_ok=True)

        assert dialogue_lines
        assert all(line.split(",")[1] != line.split(",")[2] for line in dialogue_lines)

    def test_ass_escape_hostile_text(self):
        """M3b: ASS escaping prevents injection of style tags."""
        from worker.media.captions import _escape_ass_text

        # Braces, backslashes, and ASS override tags must be escaped
        hostile = r"Test {\\b1}bold{\b0} and \N newline"
        escaped = _escape_ass_text(hostile)

        assert r"\{" in escaped
        assert r"\}" in escaped
        assert r"{\b0}" not in escaped

    def test_ass_animation_none(self):
        """M3b: Animation 'none' produces no ASS tags."""
        from worker.media.captions import _build_ass_animation_tag

        tag = _build_ass_animation_tag("none", 0.5, 0.85, 1080, 1920, 300)
        assert tag == ""

    def test_ass_animation_fade_in(self):
        """M3b: Animation 'fade_in' produces \\fad tag."""
        from worker.media.captions import _build_ass_animation_tag

        tag = _build_ass_animation_tag("fade_in", 0.5, 0.85, 1080, 1920, 300)
        assert "\\fad(" in tag
        assert "300," in tag
        assert ",0)" in tag

    def test_ass_animation_slide_up(self):
        """M3b: Animation 'slide_up' produces \\move tag from bottom."""
        from worker.media.captions import _build_ass_animation_tag

        tag = _build_ass_animation_tag("slide_up", 0.5, 0.85, 1080, 1920, 300)
        assert "\\move(" in tag
        # Should move from y > 1920 (off-screen bottom) to y = 0.85 * 1920

    def test_ass_animation_slide_down(self):
        """M3b: Animation 'slide_down' produces \\move tag from top."""
        from worker.media.captions import _build_ass_animation_tag

        tag = _build_ass_animation_tag("slide_down", 0.5, 0.5, 1080, 1920, 300)
        assert "\\move(" in tag
        # Should move from y < 0 (off-screen top) to y = 0.5 * 1920

    def test_ass_animation_slide_left(self):
        """M3b: Animation 'slide_left' produces \\move tag from right."""
        from worker.media.captions import _build_ass_animation_tag

        tag = _build_ass_animation_tag("slide_left", 0.5, 0.5, 1080, 1920, 300)
        assert "\\move(" in tag
        # Should move from x > 1080 (off-screen right) to x = 0.5 * 1080

    def test_ass_animation_slide_right(self):
        """M3b: Animation 'slide_right' produces \\move tag from left."""
        from worker.media.captions import _build_ass_animation_tag

        tag = _build_ass_animation_tag("slide_right", 0.5, 0.5, 1080, 1920, 300)
        assert "\\move(" in tag
        # Should move from x < 0 (off-screen left) to x = 0.5 * 1080

    def test_slide_dialogue_uses_move_without_pos(self):
        from worker.media.captions import _build_ass_dialogue

        dialogue = _build_ass_dialogue(
            self._event(animation="slide_up", animation_duration_ms=300),
            1080,
            1920,
        )

        assert r"\move(" in dialogue
        assert r"\pos(" not in dialogue

    def test_ass_file_preserves_per_event_styles(self, tmp_path):
        from worker.media.captions import _create_ass_file

        ass_path = _create_ass_file(
            [self._event(bold=True), self._event(italic=True, start_ms=1000, end_ms=2000)],
            1080,
            1920,
            tmp_path,
        )
        try:
            content = ass_path.read_text(encoding="utf-8")
        finally:
            ass_path.unlink(missing_ok=True)

        assert "Style: Caption0" in content
        assert "Style: Caption1" in content
        assert ",Caption0," in content
        assert ",Caption1," in content

    def test_subprocess_arg_list_no_shell(self, tmp_path, monkeypatch):
        """M3b: render_captions uses argument list with shell=False."""
        from worker.media.captions import render_captions
        from unittest.mock import patch

        monkeypatch.chdir(tmp_path)
        video_path = Path("test_video.mp4")
        video_path.write_bytes(b"placeholder")

        output_path = Path("nested/output.mp4")
        caption_events = [self._event()]

        request = CaptionRenderRequest(
            video_path=video_path,
            output_path=output_path,
            caption_events=caption_events,
            video_width=1080,
            video_height=1920
        )

        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            render_captions(request)

            # Verify subprocess.run was called with a list (not a string)
            assert mock_run.called
            call_args = mock_run.call_args
            cmd = call_args[0][0]
            assert isinstance(cmd, list)
            assert "ffmpeg" in cmd[0]
            assert Path(cmd[cmd.index("-i") + 1]).is_absolute()
            assert Path(cmd[-1]).is_absolute()
            # Verify shell was not used (default is False, or explicitly False)
            if "shell" in call_args[1]:
                assert call_args[1]["shell"] is False

    def test_ass_preserves_background_stroke_shadow_simultaneously(self, tmp_path):
        """M3b: ASS document retains background, stroke, and shadow all at once."""
        from worker.media.captions import _create_ass_file

        event = self._event(
            background_enabled=True,
            background_color_rgb=(10, 20, 30),
            background_alpha=0.6,
            background_padding=15,
            stroke_color_rgb=(50, 60, 70),
            stroke_width=3,
            shadow_enabled=True,
            shadow_color_rgb=(80, 90, 100),
            shadow_alpha=0.8,
            shadow_offset=5
        )

        ass_path = _create_ass_file([event], 1080, 1920, tmp_path)
        try:
            content = ass_path.read_text(encoding="utf-8")
        finally:
            ass_path.unlink(missing_ok=True)

        style_lines = {
            line.split(",", 1)[0]: line.split(",")
            for line in content.splitlines()
            if line.startswith("Style: Caption")
        }
        background = style_lines["Style: CaptionBg0"]
        foreground = style_lines["Style: Caption0"]

        # BorderStyle=3 draws its box with OutlineColour/Outline. The duplicate
        # text is transparent so only the configured background is visible.
        assert background[3].startswith("&HFF")
        assert background[5] == "&H661E140A"
        assert background[15:18] == ["3", "15", "0"]

        # Foreground independently retains stroke and shadow RGBA/depth.
        assert foreground[5] == "&H00463C32"
        assert foreground[6] == "&H32645A50"
        assert foreground[15:18] == ["1", "3", "5"]

    def test_ass_background_and_foreground_share_slide_animation(self, tmp_path):
        from worker.media.captions import _create_ass_file

        event = self._event(
            background_enabled=True,
            background_alpha=0.6,
            background_padding=15,
            animation="slide_left",
            animation_duration_ms=300,
        )
        ass_path = _create_ass_file([event], 1080, 1920, tmp_path)
        try:
            dialogue_lines = [
                line for line in ass_path.read_text(encoding="utf-8").splitlines()
                if line.startswith("Dialogue:")
            ]
        finally:
            ass_path.unlink(missing_ok=True)

        assert len(dialogue_lines) == 4
        assert dialogue_lines[0].startswith("Dialogue: 0,")
        assert dialogue_lines[1].startswith("Dialogue: 1,")
        assert dialogue_lines[0].count(r"\move(") == 1
        assert dialogue_lines[1].count(r"\move(") == 1
        assert dialogue_lines[0].split(r"\move(", 1)[1].split(")", 1)[0] == (
            dialogue_lines[1].split(r"\move(", 1)[1].split(")", 1)[0]
        )
        assert r"\pos(" in dialogue_lines[2]
        assert r"\pos(" in dialogue_lines[3]
