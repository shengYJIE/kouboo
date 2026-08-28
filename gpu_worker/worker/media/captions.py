"""
Caption rendering for video using FFmpeg drawtext filter.

This module generates FFmpeg filter chains to burn captions into video:
- Synchronizes caption appearance to sentence timeline
- Applies custom styles (font, color, position, animation)
- Falls back to known fonts when requested font is missing
- Supports normalized coordinates for resolution-independent positioning
"""

import logging
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from worker.media.font_registry import (
    BUNDLED_FONT_FAMILIES,
    font_file_for,
    fonts_dir,
)

logger = logging.getLogger(__name__)


CAPTION_BREAKS = re.compile(r"[，。！？；、：,.!?;:\r\n]+")


def caption_display_width(text: str) -> int:
    """Return terminal-style display width without adding a layout dependency."""
    return sum(
        2 if unicodedata.east_asian_width(char) in {"F", "W"} else 1
        for char in text
    )


def _split_by_display_width(text: str, max_display_width: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_width = 0
    for char in text.strip():
        width = 2 if unicodedata.east_asian_width(char) in {"F", "W"} else 1
        if current and current_width + width > max_display_width:
            chunk = "".join(current).strip()
            if chunk:
                chunks.append(chunk)
            current = []
            current_width = 0
        if current or not char.isspace():
            current.append(char)
            current_width += width
    tail = "".join(current).strip()
    if tail:
        chunks.append(tail)
    return chunks


def split_caption_phrases(
    text: str,
    max_display_width: int = 32,
) -> list[str]:
    """Split punctuation-delimited narration into bounded single-line phrases."""
    compact = " ".join(text.split())
    return [
        chunk
        for fragment in CAPTION_BREAKS.split(compact)
        for chunk in _split_by_display_width(fragment, max(1, max_display_width))
    ]


# Font fallback chain
FONT_FALLBACK = {
    "Noto Sans SC": ["NotoSansSC-Regular", "NotoSansCJKsc-Regular", "Arial", "sans-serif"],
    "Arial": ["Arial", "Helvetica", "sans-serif"],
    "Helvetica": ["Helvetica", "Arial", "sans-serif"],
    "PingFang SC": ["PingFangSC-Regular", "Noto Sans SC", "Arial"],
    "Microsoft YaHei": ["MicrosoftYaHei", "微软雅黑", "Noto Sans SC", "Arial"],
    "Noto Serif SC": ["NotoSerifSC-Regular", "NotoSerifCJKsc-Regular", "Times New Roman"],
    "Times New Roman": ["TimesNewRoman", "Times", "serif"],
    "Courier New": ["CourierNew", "Courier", "monospace"],
    "Source Code Pro": ["SourceCodePro-Regular", "Courier New", "monospace"],
}


@dataclass
class CaptionEvent:
    """A single caption event with timing and style.

    Timing must match sentence boundaries from timeline.
    """
    start_ms: int
    end_ms: int
    text: str
    font_family: str
    font_size: int
    text_color_rgb: tuple[int, int, int]
    text_color_alpha: float
    stroke_color_rgb: tuple[int, int, int]
    stroke_width: int
    background_enabled: bool
    background_color_rgb: tuple[int, int, int]
    background_alpha: float
    background_padding: int
    x_normalized: float  # 0.0-1.0
    y_normalized: float  # 0.0-1.0
    horizontal_align: str  # left, center, right
    animation: str
    animation_duration_ms: int
    exit_animation: str = "none"
    exit_animation_duration_ms: int = 0
    bold: bool = False
    italic: bool = False
    underline: bool = False
    shadow_enabled: bool = False
    shadow_color_rgb: tuple[int, int, int] = (0, 0, 0)
    shadow_offset: int = 3
    shadow_alpha: float = 1.0

    @property
    def duration_ms(self) -> int:
        """Duration of this caption event."""
        return self.end_ms - self.start_ms


@dataclass
class CaptionRenderRequest:
    """Request to render captions onto video."""
    video_path: Path
    output_path: Path
    caption_events: List[CaptionEvent]
    video_width: int = 1080
    video_height: int = 1920


@dataclass
class CaptionRenderResult:
    """Result of caption rendering."""
    success: bool
    output_path: Optional[Path] = None
    error: Optional[str] = None


def _caption_phase_windows(event: CaptionEvent) -> list[tuple[str, int, int]]:
    duration = event.duration_ms
    if duration <= 0:
        return []
    enter_requested = (
        max(0, event.animation_duration_ms) if event.animation != "none" else 0
    )
    exit_requested = (
        max(0, event.exit_animation_duration_ms)
        if event.exit_animation != "none"
        else 0
    )
    stable_reserve = min(250, max(1, duration // 3))
    motion_budget = max(0, duration - stable_reserve)
    requested_motion = enter_requested + exit_requested
    if requested_motion > motion_budget and requested_motion:
        enter_duration = enter_requested * motion_budget // requested_motion
        exit_duration = motion_budget - enter_duration
    else:
        enter_duration = enter_requested
        exit_duration = exit_requested

    stable_start = event.start_ms + enter_duration
    stable_end = event.end_ms - exit_duration
    windows: list[tuple[str, int, int]] = []
    if enter_duration:
        windows.append(("enter", event.start_ms, stable_start))
    if stable_start < stable_end:
        windows.append(("stable", stable_start, stable_end))
    if exit_duration:
        windows.append(("exit", stable_end, event.end_ms))
    return windows


def _escape_ass_text(text: str) -> str:
    """Escape text for ASS subtitle format.

    Args:
        text: Raw text that may contain special characters

    Returns:
        Escaped text safe for ASS dialogue events
    """
    # Escape backslash first (order matters)
    escaped = text.replace('\\', '\\\\')
    # Escape braces to prevent ASS override tag injection
    escaped = escaped.replace('{', '\\{')
    escaped = escaped.replace('}', '\\}')
    # Convert CR/LF to ASS line breaks
    escaped = escaped.replace('\r\n', '\\N')
    escaped = escaped.replace('\n', '\\N')
    escaped = escaped.replace('\r', '\\N')
    return escaped


def _build_ass_animation_tag(
    animation: str,
    x_norm: float,
    y_norm: float,
    video_width: int,
    video_height: int,
    duration_ms: int
) -> str:
    """Build ASS animation override tag.

    Args:
        animation: Animation type (none, fade_in, slide_up, etc.)
        x_norm: Target x position (normalized 0.0-1.0)
        y_norm: Target y position (normalized 0.0-1.0)
        video_width: Video width in pixels
        video_height: Video height in pixels
        duration_ms: Animation duration in milliseconds

    Returns:
        ASS override tag string (empty if animation is 'none')
    """
    if animation == "none":
        return ""

    x_px = int(x_norm * video_width)
    y_px = int(y_norm * video_height)

    if animation == "fade_in":
        # \fad(fade_in_ms, fade_out_ms)
        return f"\\fad({duration_ms},0)"

    elif animation == "slide_up":
        # Move from below screen to target position
        start_y = video_height + 100  # Off-screen bottom
        return f"\\move({x_px},{start_y},{x_px},{y_px},0,{duration_ms})"

    elif animation == "slide_down":
        # Move from above screen to target position
        start_y = -100  # Off-screen top
        return f"\\move({x_px},{start_y},{x_px},{y_px},0,{duration_ms})"

    elif animation == "slide_left":
        # Move from right of screen to target position
        start_x = video_width + 100  # Off-screen right
        return f"\\move({start_x},{y_px},{x_px},{y_px},0,{duration_ms})"

    elif animation == "slide_right":
        # Move from left of screen to target position
        start_x = -100  # Off-screen left
        return f"\\move({start_x},{y_px},{x_px},{y_px},0,{duration_ms})"

    return ""


def _build_phase_animation_tag(
    event: CaptionEvent,
    phase: str,
    video_width: int,
    video_height: int,
    duration_ms: int,
) -> str:
    if phase == "stable":
        return ""
    animation = event.animation if phase == "enter" else event.exit_animation
    x_px = int(event.x_normalized * video_width)
    y_px = int(event.y_normalized * video_height)
    fade = min(120, duration_ms)
    if animation == "fade_in":
        return f"\\fad({duration_ms},0)"
    if animation == "fade_out":
        return f"\\fad(0,{duration_ms})"
    if animation == "bounce":
        midpoint = duration_ms // 2
        return (
            f"\\fscx70\\fscy70"
            f"\\t(0,{midpoint},\\fscx110\\fscy110)"
            f"\\t({midpoint},{duration_ms},\\fscx100\\fscy100)"
        )
    if animation == "zoom":
        return (
            f"\\fscx60\\fscy60"
            f"\\t(0,{duration_ms},\\fscx100\\fscy100)"
        )
    if animation == "zoom_out":
        return (
            f"\\fscx100\\fscy100"
            f"\\t(0,{duration_ms},\\fscx85\\fscy85)\\fad(0,{fade})"
        )
    if animation in {"rise", "float_up"}:
        if phase == "enter":
            return f"\\move({x_px},{y_px + 60},{x_px},{y_px},0,{duration_ms})\\fad({fade},0)"
        return f"\\move({x_px},{y_px},{x_px},{y_px - 60},0,{duration_ms})\\fad(0,{fade})"
    if animation == "slide_left":
        if phase == "enter":
            return f"\\move({video_width + 100},{y_px},{x_px},{y_px},0,{duration_ms})"
        return f"\\move({x_px},{y_px},{-100},{y_px},0,{duration_ms})\\fad(0,{fade})"
    if phase == "enter":
        return _build_ass_animation_tag(
            animation,
            event.x_normalized,
            event.y_normalized,
            video_width,
            video_height,
            duration_ms,
        )
    return ""


def _get_font_with_fallback(font_family: str) -> str:
    """Get font file path with fallback chain.

    Args:
        font_family: Requested font family name

    Returns:
        Font file path or fallback font name

    Side effects:
        Logs warning if requested font is not available
    """
    if font_family in BUNDLED_FONT_FAMILIES:
        font_file_for(font_family)
        return font_family

    if font_family not in FONT_FALLBACK:
        logger.warning(f"Unknown font family '{font_family}', using default 'Noto Sans SC'")
        font_family = "Noto Sans SC"

    # For now, return the first font in fallback chain
    # In production, would check system for font availability
    fallback_chain = FONT_FALLBACK[font_family]
    selected_font = fallback_chain[0]

    # Log if using fallback
    if selected_font != font_family:
        logger.info(f"Font '{font_family}' not found, using fallback '{selected_font}'")

    return selected_font


def _escape_filter_path(path: Path) -> str:
    return (
        str(path.resolve())
        .replace("\\", "/")
        .replace(":", r"\:")
        .replace("'", r"\'")
        .replace(",", r"\,")
    )


def _build_ass_style(
    event: CaptionEvent,
    video_width: int,
    video_height: int,
    style_name: str = "Default",
    layer_type: str = "foreground",
) -> str:
    """Build ASS style definition for a caption event.

    Args:
        event: Caption event with style information
        video_width: Video width in pixels
        video_height: Video height in pixels
        style_name: Name for this style
        layer_type: "foreground" for text/stroke/shadow, "background" for box

    Returns:
        ASS Style line
    """
    # Font
    font = _get_font_with_fallback(event.font_family)
    font_size = event.font_size

    # Bold/Italic/Underline flags
    bold = -1 if event.bold else 0
    italic = -1 if event.italic else 0
    underline = -1 if event.underline else 0

    # Alignment: ASS uses numeric alignment (1-9, numpad layout)
    if event.horizontal_align == "left":
        align_base = 1
    elif event.horizontal_align == "right":
        align_base = 3
    else:  # center
        align_base = 2
    alignment = align_base + 6  # Bottom alignment (7/8/9)

    if layer_type == "background":
        # BorderStyle=3 uses OutlineColour/Outline for its opaque box.
        # Hide the duplicate text and render only the configured box.
        bg_alpha = int((1.0 - event.background_alpha) * 255)
        primary_color = "&HFF000000"
        outline_color = (
            f"&H{bg_alpha:02X}{event.background_color_rgb[2]:02X}"
            f"{event.background_color_rgb[1]:02X}{event.background_color_rgb[0]:02X}"
        )
        outline_width = event.background_padding
        shadow_color = "&HFF000000"
        shadow_offset = 0
        border_style = 3

    else:  # foreground
        # Primary color (text)
        primary_alpha = int((1.0 - event.text_color_alpha) * 255)
        primary_color = f"&H{primary_alpha:02X}{event.text_color_rgb[2]:02X}{event.text_color_rgb[1]:02X}{event.text_color_rgb[0]:02X}"

        # Outline color (stroke)
        outline_alpha = 0  # Fully opaque
        outline_color = f"&H{outline_alpha:02X}{event.stroke_color_rgb[2]:02X}{event.stroke_color_rgb[1]:02X}{event.stroke_color_rgb[0]:02X}"
        outline_width = event.stroke_width

        # Shadow color
        if event.shadow_enabled:
            shadow_alpha = int((1.0 - event.shadow_alpha) * 255)
            shadow_color = f"&H{shadow_alpha:02X}{event.shadow_color_rgb[2]:02X}{event.shadow_color_rgb[1]:02X}{event.shadow_color_rgb[0]:02X}"
            shadow_offset = event.shadow_offset
        else:
            shadow_color = "&H00000000"
            shadow_offset = 0

        border_style = 1  # Outline+shadow

    # Style format:
    # Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour,
    # Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle,
    # BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
    style_line = (
        f"Style: {style_name},{font},{font_size},{primary_color},&H00FFFFFF,{outline_color},{shadow_color},"
        f"{bold},{italic},{underline},0,100,100,0,0,"
        f"{border_style},{outline_width},{shadow_offset},{alignment},10,10,10,1"
    )

    return style_line


def _build_ass_dialogue(
    event: CaptionEvent,
    video_width: int,
    video_height: int,
    style_name: str = "Default",
    layer_type: str = "foreground",
    phase: str = "enter",
    start_ms: int | None = None,
    end_ms: int | None = None,
) -> str:
    """Build ASS dialogue event for a caption.

    Args:
        event: Caption event with text, timing, and animation
        video_width: Video width in pixels
        video_height: Video height in pixels
        style_name: Name of the style to use
        layer_type: "foreground" or "background"

    Returns:
        ASS Dialogue line
    """
    # Convert timing to ASS format (h:mm:ss.cs)
    effective_start_ms = event.start_ms if start_ms is None else start_ms
    effective_end_ms = event.end_ms if end_ms is None else end_ms
    start_cs = effective_start_ms // 10
    end_cs = effective_end_ms // 10

    start_h = start_cs // 360000
    start_m = (start_cs % 360000) // 6000
    start_s = (start_cs % 6000) // 100
    start_cs_part = start_cs % 100

    end_h = end_cs // 360000
    end_m = (end_cs % 360000) // 6000
    end_s = (end_cs % 6000) // 100
    end_cs_part = end_cs % 100

    start_time = f"{start_h}:{start_m:02d}:{start_s:02d}.{start_cs_part:02d}"
    end_time = f"{end_h}:{end_m:02d}:{end_s:02d}.{end_cs_part:02d}"

    # Position
    x_px = int(event.x_normalized * video_width)
    y_px = int(event.y_normalized * video_height)

    # Both layers must move/fade together so the box stays behind the text.
    anim_tag = _build_phase_animation_tag(
        event,
        phase,
        video_width,
        video_height,
        effective_end_ms - effective_start_ms,
    )

    # Escape text
    escaped_text = _escape_ass_text(event.text)

    position_tag = "" if anim_tag.startswith("\\move") else f"\\pos({x_px},{y_px})"
    dialogue_text = f"{{{position_tag}{anim_tag}}}{escaped_text}"

    # Layer: background=0, foreground=1
    layer = 0 if layer_type == "background" else 1

    # Dialogue format:
    # Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
    dialogue_line = f"Dialogue: {layer},{start_time},{end_time},{style_name},,0,0,0,,{dialogue_text}"

    return dialogue_line


def _create_ass_file(
    caption_events: list[CaptionEvent],
    video_width: int,
    video_height: int,
    output_dir: Path
) -> Path:
    """Create temporary ASS subtitle file.

    Args:
        caption_events: List of caption events
        video_width: Video width in pixels
        video_height: Video height in pixels
        output_dir: Directory to create ASS file in

    Returns:
        Path to created ASS file
    """
    # Create ASS file with safe generated name
    fd, ass_path = tempfile.mkstemp(suffix='.ass', dir=output_dir, text=True)

    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            # ASS header
            f.write("[Script Info]\n")
            f.write("Title: Kouboo Captions\n")
            f.write("ScriptType: v4.00+\n")
            f.write(f"PlayResX: {video_width}\n")
            f.write(f"PlayResY: {video_height}\n")
            f.write("ScaledBorderAndShadow: yes\n")
            f.write("\n")

            # Styles section (one style per event, plus background styles if needed)
            f.write("[V4+ Styles]\n")
            f.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
                   "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
                   "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n")

            for index, event in enumerate(caption_events):
                # Background style if background is enabled
                if event.background_enabled:
                    f.write(
                        _build_ass_style(
                            event,
                            video_width,
                            video_height,
                            style_name=f"CaptionBg{index}",
                            layer_type="background",
                        )
                        + "\n"
                    )

                # Foreground style (always)
                f.write(
                    _build_ass_style(
                        event,
                        video_width,
                        video_height,
                        style_name=f"Caption{index}",
                        layer_type="foreground",
                    )
                    + "\n"
                )
            f.write("\n")

            # Events section
            f.write("[Events]\n")
            f.write("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

            for index, event in enumerate(caption_events):
                for phase, start_ms, end_ms in _caption_phase_windows(event):
                    if end_ms // 10 <= start_ms // 10:
                        continue
                    if event.background_enabled:
                        f.write(
                            _build_ass_dialogue(
                                event,
                                video_width,
                                video_height,
                                style_name=f"CaptionBg{index}",
                                layer_type="background",
                                phase=phase,
                                start_ms=start_ms,
                                end_ms=end_ms,
                            )
                            + "\n"
                        )
                    f.write(
                        _build_ass_dialogue(
                            event,
                            video_width,
                            video_height,
                            style_name=f"Caption{index}",
                            layer_type="foreground",
                            phase=phase,
                            start_ms=start_ms,
                            end_ms=end_ms,
                        )
                        + "\n"
                    )

        return Path(ass_path)

    except Exception:
        # Clean up on error
        try:
            Path(ass_path).unlink(missing_ok=True)
        except Exception:
            pass
        raise


def render_captions(request: CaptionRenderRequest) -> CaptionRenderResult:
    """Render captions onto video using FFmpeg with ASS subtitles.

    Args:
        request: Caption render request with video and caption events

    Returns:
        CaptionRenderResult with success status and output path
    """
    import subprocess

    if not request.video_path.exists():
        return CaptionRenderResult(
            success=False,
            error=f"Video file not found: {request.video_path}"
        )

    if not request.caption_events:
        # No captions: just copy video
        logger.info("No captions to render, copying video")
        try:
            import shutil
            shutil.copy(request.video_path, request.output_path)
            return CaptionRenderResult(success=True, output_path=request.output_path)
        except Exception as e:
            return CaptionRenderResult(success=False, error=f"Failed to copy video: {e}")

    ass_file = None
    try:
        # Create ASS subtitle file in output directory
        input_path = request.video_path.resolve()
        output_path = request.output_path.resolve()
        output_dir = output_path.parent
        output_dir.mkdir(parents=True, exist_ok=True)

        ass_file = _create_ass_file(
            request.caption_events,
            request.video_width,
            request.video_height,
            output_dir
        )

        # Build ffmpeg command using subtitles filter with safe basename
        # Set cwd to output_dir so only the basename is passed to the filter
        ass_basename = ass_file.name

        font_directory = _escape_filter_path(fonts_dir())
        cmd = [
            'ffmpeg',
            '-i', str(input_path),
            '-vf', f"subtitles={ass_basename}:fontsdir='{font_directory}'",
            '-c:v', 'libx264',
            '-preset', 'veryfast',
            '-crf', '23',
            '-pix_fmt', 'yuv420p',
            '-c:a', 'copy',
            '-y',  # Overwrite output
            str(output_path)
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=str(output_dir)
        )

        if result.returncode != 0:
            logger.error(f"FFmpeg caption rendering failed: {result.stderr}")
            return CaptionRenderResult(
                success=False,
                error=f"FFmpeg error: {result.stderr}"
            )

        return CaptionRenderResult(
            success=True,
            output_path=request.output_path
        )

    except Exception as e:
        logger.error(f"Caption rendering failed: {e}", exc_info=True)
        return CaptionRenderResult(
            success=False,
            error=str(e)
        )

    finally:
        # Clean up temporary ASS file
        if ass_file is not None:
            try:
                ass_file.unlink(missing_ok=True)
            except Exception as e:
                logger.warning(f"Failed to remove temporary ASS file {ass_file}: {e}")


def validate_caption_timeline_match(
    caption_events: List[CaptionEvent],
    timeline_entries: List
) -> bool:
    """Validate that caption events match sentence timeline boundaries.

    Args:
        caption_events: List of caption events
        timeline_entries: List of TimelineEntry from timeline.py

    Returns:
        True if all caption events align with timeline, False otherwise

    This ensures the contract that caption switching happens exactly
    at sentence boundaries, never mid-sentence. One caption per sentence.
    """
    # Enforce equal counts
    if len(caption_events) != len(timeline_entries):
        logger.error(
            f"Caption count ({len(caption_events)}) does not match timeline entry count ({len(timeline_entries)})"
        )
        return False

    # Check pairwise exact boundary match in timeline order
    for i, (event, entry) in enumerate(zip(caption_events, timeline_entries)):
        if event.start_ms != entry.start_ms:
            logger.error(
                f"Caption {i} starts at {event.start_ms}ms, but timeline entry starts at {entry.start_ms}ms"
            )
            return False
        if event.end_ms != entry.end_ms:
            logger.error(
                f"Caption {i} ends at {event.end_ms}ms, but timeline entry ends at {entry.end_ms}ms"
            )
            return False

    return True
