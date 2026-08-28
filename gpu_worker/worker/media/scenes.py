"""
Scene rendering for asset composition in videos.

This module handles:
- Picture-in-picture (PIP) asset overlay
- Fullscreen asset composition
- Asset duration matching to sentence duration
- Layer ordering (background → avatar → asset → captions)
"""

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from worker.media.ffmpeg import render_timeout_seconds, run_interruptible
from worker.media.storyboard import StoryboardInterval

logger = logging.getLogger(__name__)


@dataclass
class AssetInfo:
    """Asset file metadata."""
    path: Path
    duration_ms: int
    width: int
    height: int
    is_video: bool
    has_video: bool = True
    has_audio: bool = True


def validate_storyboard_video_asset(
    asset_id: int,
    info: AssetInfo,
    *,
    require_audio: bool = True,
) -> None:
    if not info.has_video:
        raise ValueError(f"storyboard video asset {asset_id} has no video stream")
    if require_audio and not info.has_audio:
        raise ValueError(f"storyboard video asset {asset_id} has no audio stream")


@dataclass
class SceneRenderRequest:
    """Request to render scene with asset composition."""
    avatar_video_path: Path
    output_path: Path
    scenes: List  # List of Scene objects from scene_schemas
    timeline: List  # List of TimelineEntry from timeline.py
    canvas_width: int = 1080
    canvas_height: int = 1920


@dataclass
class SceneRenderResult:
    """Result of scene rendering."""
    success: bool
    output_path: Optional[Path] = None
    error: Optional[str] = None


@dataclass
class StoryboardRenderRequest:
    avatar_video_path: Path
    speech_audio_path: Path
    output_path: Path
    intervals: List[StoryboardInterval]
    canvas_width: int = 1080
    canvas_height: int = 1920
    cancel_check: Callable[[], bool] | None = None
    expected_duration_ms: int | None = None


def render_storyboard(request: StoryboardRenderRequest) -> SceneRenderResult:
    """Compose ordered speech and insert intervals with their matching audio."""
    required = [request.avatar_video_path, request.speech_audio_path]
    required.extend(
        interval.asset.path
        for interval in request.intervals
        if interval.asset is not None
    )
    required.extend(
        interval.overlay.asset.path
        for interval in request.intervals
        if interval.overlay is not None
    )
    missing = next((path for path in required if not path.exists()), None)
    if missing is not None:
        return SceneRenderResult(success=False, error=f"Asset not found: {missing}")
    if not request.intervals:
        return SceneRenderResult(success=False, error="Storyboard cannot be empty")
    expected_duration_ms = (
        request.expected_duration_ms or request.intervals[-1].end_ms
    )
    expected_frames = round(expected_duration_ms * 25 / 1000)

    try:
        assets = []
        for path in required[2:]:
            if path not in assets:
                assets.append(path)
        input_indexes = {path: index + 2 for index, path in enumerate(assets)}
        cmd = ["ffmpeg", "-y", "-i", str(request.avatar_video_path), "-i", str(request.speech_audio_path)]
        image_paths = {
            asset.path
            for interval in request.intervals
            for asset in (interval.asset, interval.overlay.asset if interval.overlay else None)
            if asset is not None and asset.media_type == "image"
        }
        loop_video_paths = {
            interval.overlay.asset.path
            for interval in request.intervals
            if interval.overlay is not None
            and interval.overlay.asset.media_type == "video"
            and interval.overlay.asset.duration_ms < interval.duration_ms
        }
        for path in assets:
            if path in image_paths:
                cmd.extend(["-loop", "1"])
            elif path in loop_video_paths:
                cmd.extend(["-stream_loop", "-1"])
            cmd.extend(["-i", str(path)])

        filters = []
        concat_inputs = []
        for index, interval in enumerate(request.intervals):
            duration = interval.duration_ms / 1000
            if interval.kind == "speech":
                source_start = (interval.speech_source_start_ms or 0) / 1000
                video_label = f"v{index}"
                filters.append(
                    f"[0:v]trim=start={source_start}:duration={duration},setpts=PTS-STARTPTS,"
                    f"scale={request.canvas_width}:{request.canvas_height}:force_original_aspect_ratio=decrease,"
                    f"pad={request.canvas_width}:{request.canvas_height}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
                    f"tpad=stop_mode=clone:stop_duration={duration},trim=duration={duration},"
                    f"setpts=PTS-STARTPTS[{video_label}]"
                )
                if interval.overlay is not None:
                    overlay = interval.overlay
                    asset_index = input_indexes[overlay.asset.path]
                    x, y = overlay.pixel_coordinates(request.canvas_width, request.canvas_height)
                    overlay_label = f"pip{index}"
                    composed_label = f"vo{index}"
                    filters.append(
                        f"[{asset_index}:v]scale={round(request.canvas_width * 0.3)}:{round(request.canvas_height * 0.3)}:"
                        f"force_original_aspect_ratio=decrease,pad={round(request.canvas_width * 0.3)}:"
                        f"{round(request.canvas_height * 0.3)}:(ow-iw)/2:(oh-ih)/2,"
                        f"trim=duration={duration},setpts=PTS-STARTPTS[{overlay_label}]"
                    )
                    filters.append(
                        f"[{video_label}][{overlay_label}]overlay={x}:{y}[{composed_label}]"
                    )
                    video_label = composed_label
                audio_label = f"a{index}"
                filters.append(
                    f"[1:a]atrim=start={source_start}:duration={duration},asetpts=PTS-STARTPTS[{audio_label}]"
                )
            else:
                asset = interval.asset
                if asset is None:
                    raise ValueError("full insert requires an asset")
                asset_index = input_indexes[asset.path]
                video_label = f"v{index}"
                filters.append(
                    f"[{asset_index}:v]scale={request.canvas_width}:{request.canvas_height}:"
                    f"force_original_aspect_ratio=decrease,pad={request.canvas_width}:{request.canvas_height}:"
                    f"(ow-iw)/2:(oh-ih)/2,setsar=1,trim=duration={duration},"
                    f"setpts=PTS-STARTPTS[{video_label}]"
                )
                audio_label = f"a{index}"
                if interval.audio_source == "asset":
                    filters.append(
                        f"[{asset_index}:a]atrim=duration={duration},asetpts=PTS-STARTPTS[{audio_label}]"
                    )
                else:
                    filters.append(
                        f"anullsrc=r=16000:cl=mono,atrim=duration={duration},asetpts=PTS-STARTPTS[{audio_label}]"
                    )
            concat_inputs.append(f"[{video_label}][{audio_label}]")

        filters.append(
            "".join(concat_inputs)
            + f"concat=n={len(request.intervals)}:v=1:a=1[storyboard_v][outa]"
        )
        filters.append(
            f"[storyboard_v]fps=25,"
            "tpad=stop_mode=clone:stop_duration=1,"
            f"trim=end_frame={expected_frames},setpts=PTS-STARTPTS[outv]"
        )
        cmd.extend(
            [
                "-filter_complex", ";".join(filters),
                "-map", "[outv]",
                "-map", "[outa]",
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-r", "25",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-shortest",
                str(request.output_path),
            ]
        )
        run_interruptible(
            cmd,
            timeout_seconds=render_timeout_seconds(expected_duration_ms),
            cancel_check=request.cancel_check,
            stage="storyboard rendering",
            expected_duration_ms=expected_duration_ms,
        )
        return SceneRenderResult(success=True, output_path=request.output_path)
    except Exception as exc:
        logger.error("Storyboard rendering failed: %s", exc, exc_info=True)
        return SceneRenderResult(success=False, error=str(exc))


def get_asset_info(asset_path: Path) -> AssetInfo:
    """Extract asset metadata using ffprobe.

    Args:
        asset_path: Path to asset file (image or video)

    Returns:
        AssetInfo with duration, dimensions, and type

    Raises:
        FileNotFoundError: If asset file doesn't exist
        RuntimeError: If ffprobe fails
    """
    if not asset_path.exists():
        raise FileNotFoundError(f"Asset file not found: {asset_path}")

    try:
        # Use ffprobe to get asset info
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "stream=duration,width,height,codec_type:format=duration",
            "-of", "json",
            str(asset_path),
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True
        )

        probe = json.loads(result.stdout)
        streams = probe.get("streams", [])
        video = next(
            (stream for stream in streams if stream.get("codec_type") == "video"),
            None,
        )
        has_video = video is not None
        has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
        raw_duration = (video or {}).get("duration") or probe.get("format", {}).get(
            "duration"
        )
        duration_s = (
            float(raw_duration)
            if raw_duration not in {None, "", "N/A"}
            else 0.0
        )
        width = int((video or {}).get("width", 0))
        height = int((video or {}).get("height", 0))

        return AssetInfo(
            path=asset_path,
            duration_ms=int(duration_s * 1000),
            width=width,
            height=height,
            is_video=has_video and duration_s > 0,
            has_video=has_video,
            has_audio=has_audio,
        )

    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"ffprobe failed: {e.stderr}") from e
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
        raise RuntimeError(f"Failed to parse ffprobe output: {e}") from e


def render_scenes(request: SceneRenderRequest) -> SceneRenderResult:
    """Render scenes with asset composition honoring timeline intervals.

    Args:
        request: Scene render request with avatar, scenes, and timeline

    Returns:
        SceneRenderResult with success status and output path

    Process:
        1. Build one FFmpeg command with all scene assets as inputs
        2. Use -stream_loop for native whole-input looping of short videos
        3. Create chained filter graph ordered by timeline
        4. Each scene overlays/replaces only during its timeline interval
        5. Preserve avatar audio and bound output to timeline duration
    """
    if not request.avatar_video_path.exists():
        return SceneRenderResult(
            success=False,
            error=f"Avatar video not found: {request.avatar_video_path}"
        )

    # If no scenes, just copy avatar video
    if not request.scenes:
        logger.info("No scenes to render, copying avatar video")
        try:
            import shutil
            shutil.copy(request.avatar_video_path, request.output_path)
            return SceneRenderResult(success=True, output_path=request.output_path)
        except Exception as e:
            return SceneRenderResult(success=False, error=f"Failed to copy video: {e}")

    # Validate timeline/scene contract
    if not request.timeline:
        return SceneRenderResult(
            success=False,
            error="Timeline cannot be empty when scenes are present"
        )

    # Validate timeline entries are positive and contiguous
    for i, entry in enumerate(request.timeline):
        if entry.duration_ms <= 0:
            return SceneRenderResult(
                success=False,
                error=f"Timeline entry {i} has non-positive duration: {entry.duration_ms}ms"
            )
        if entry.start_ms < 0 or entry.end_ms <= entry.start_ms:
            return SceneRenderResult(
                success=False,
                error=f"Timeline entry {i} has invalid start/end: {entry.start_ms}-{entry.end_ms}ms"
            )
        if i > 0:
            prev_entry = request.timeline[i - 1]
            if entry.start_ms != prev_entry.end_ms:
                return SceneRenderResult(
                    success=False,
                    error=f"Timeline entry {i} is not contiguous: starts at {entry.start_ms}ms but previous ends at {prev_entry.end_ms}ms"
                )

    # Check for duplicate timeline sentence IDs
    timeline_sentence_ids = [e.sentence_id for e in request.timeline]
    if len(timeline_sentence_ids) != len(set(timeline_sentence_ids)):
        return SceneRenderResult(
            success=False,
            error="Duplicate sentence IDs found in timeline"
        )

    # Calculate total timeline duration from the maximum validated end_ms
    timeline_end_ms = max(entry.end_ms for entry in request.timeline)
    timeline_duration_s = timeline_end_ms / 1000.0

    try:
        # Build scene lookup by sentence_id
        scene_map = {scene.sentence_id: scene for scene in request.scenes}

        # Check for duplicate scene sentence IDs
        if len(scene_map) != len(request.scenes):
            return SceneRenderResult(
                success=False,
                error="Duplicate scene sentence IDs found"
            )

        # Validate all scenes have timeline entries and required assets exist
        for scene in request.scenes:
            timeline_entry = next((e for e in request.timeline if e.sentence_id == scene.sentence_id), None)
            if timeline_entry is None:
                return SceneRenderResult(
                    success=False,
                    error=f"Scene sentence_id '{scene.sentence_id}' not found in timeline"
                )

            # Active scenes (pip/fullscreen) must have a valid asset
            if scene.mode in ("pip", "fullscreen"):
                if not scene.asset_path:
                    return SceneRenderResult(
                        success=False,
                        error=f"Scene '{scene.sentence_id}' mode '{scene.mode}' requires asset_path"
                    )
                if not scene.asset_path.exists():
                    return SceneRenderResult(
                        success=False,
                        error=f"Asset not found: {scene.asset_path}"
                    )

            # PIP scenes must have pip_config
            if scene.mode == "pip" and not scene.pip_config:
                return SceneRenderResult(
                    success=False,
                    error=f"PIP scene '{scene.sentence_id}' requires pip_config"
                )

        # Build FFmpeg command with avatar as input 0
        cmd = ['ffmpeg', '-i', str(request.avatar_video_path)]

        # Add all scene assets as additional inputs, using -stream_loop for short videos that need looping
        input_index = 1
        scene_input_map = {}
        for scene in request.scenes:
            if scene.mode != "none" and scene.asset_path:
                # Get timeline entry for this scene
                timeline_entry = next((e for e in request.timeline if e.sentence_id == scene.sentence_id), None)
                if timeline_entry and scene.fit_mode == "loop":
                    # Check if asset needs looping
                    asset_info = get_asset_info(scene.asset_path)
                    if asset_info.is_video and asset_info.duration_ms > 0 and asset_info.duration_ms < timeline_entry.duration_ms:
                        # Use FFmpeg native stream looping: -stream_loop -1 means loop indefinitely
                        cmd.extend(['-stream_loop', '-1'])

                cmd.extend(['-i', str(scene.asset_path)])
                scene_input_map[scene.sentence_id] = input_index
                input_index += 1

        # Build filter chain: process scenes in timeline order
        filter_parts = []
        current_stream = "[0:v]"
        stream_counter = 0

        for entry in request.timeline:
            scene = scene_map.get(entry.sentence_id)

            if scene and scene.mode in ("pip", "fullscreen") and scene.asset_path:
                # Get asset info
                asset_info = get_asset_info(scene.asset_path)
                asset_input_idx = scene_input_map[scene.sentence_id]

                # Prepare asset: scale, loop/freeze/trim, then trim to timeline interval
                asset_filter = f"[{asset_input_idx}:v]"

                # Scale and pad to target size
                if scene.mode == "pip":
                    pip_coords = scene.pip_config.to_pixel_coords(request.canvas_width, request.canvas_height)
                    target_w = pip_coords['width_px']
                    target_h = pip_coords['height_px']
                else:  # fullscreen
                    target_w = request.canvas_width
                    target_h = request.canvas_height

                asset_filter += f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                asset_filter += f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2"

                # Handle duration adjustment
                if asset_info.is_video:
                    if asset_info.duration_ms < entry.duration_ms:
                        if scene.fit_mode == "freeze":
                            pad_duration = (entry.duration_ms - asset_info.duration_ms) / 1000.0
                            asset_filter += f",tpad=stop_mode=clone:stop_duration={pad_duration}"
                        # For loop mode, -stream_loop already applied at input, just trim to exact duration
                else:
                    # Image: loop indefinitely
                    asset_filter += ",loop=loop=-1:size=1,setpts=N/FRAME_RATE/TB"

                # Trim to exact sentence duration
                duration_s = entry.duration_ms / 1000.0
                asset_filter += f",trim=duration={duration_s},setpts=PTS-STARTPTS"

                # Set timestamp offset to align with timeline start
                start_s = entry.start_ms / 1000.0
                asset_filter += f",setpts=PTS+{start_s}/TB"

                asset_label = f"[asset{stream_counter}]"
                asset_filter += asset_label
                filter_parts.append(asset_filter)

                # Overlay or replace based on mode
                if scene.mode == "pip":
                    pip_coords = scene.pip_config.to_pixel_coords(request.canvas_width, request.canvas_height)
                    overlay_filter = f"{current_stream}{asset_label}overlay={pip_coords['x_px']}:{pip_coords['y_px']}:enable='between(t,{start_s},{start_s + duration_s})'"

                    # Add border if configured
                    if scene.pip_config.border_width > 0:
                        r, g, b = scene.pip_config.border_color_rgb
                        border_color = f"0x{r:02x}{g:02x}{b:02x}"
                        overlay_filter += f",drawbox=x={pip_coords['x_px']}:y={pip_coords['y_px']}:w={pip_coords['width_px']}:h={pip_coords['height_px']}:color={border_color}:thickness={scene.pip_config.border_width}:enable='between(t,{start_s},{start_s + duration_s})'"

                    stream_counter += 1
                    next_stream = f"[v{stream_counter}]"
                    overlay_filter += next_stream
                    filter_parts.append(overlay_filter)
                    current_stream = next_stream

                elif scene.mode == "fullscreen":
                    # Fullscreen replaces avatar during interval
                    overlay_filter = f"{current_stream}{asset_label}overlay=0:0:enable='between(t,{start_s},{start_s + duration_s})'"
                    stream_counter += 1
                    next_stream = f"[v{stream_counter}]"
                    overlay_filter += next_stream
                    filter_parts.append(overlay_filter)
                    current_stream = next_stream

        # Final output stream
        final_stream = current_stream if filter_parts else "[0:v]"

        # Build complete filter_complex
        if filter_parts:
            filter_complex = ";".join(filter_parts)
            cmd.extend(['-filter_complex', filter_complex])
            # Map final video stream
            if final_stream.startswith("["):
                final_label = final_stream.strip("[]")
                cmd.extend(['-map', f'[{final_label}]'])
            else:
                cmd.extend(['-map', final_stream])
        else:
            cmd.extend(['-map', '0:v'])

        # Map avatar audio and bound duration
        cmd.extend(['-map', '0:a?', '-codec:a', 'copy'])
        cmd.extend(['-t', str(timeline_duration_s)])
        cmd.extend(['-y', str(request.output_path)])

        logger.info(f"Running scene render command with {len(request.scenes)} scenes")
        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            logger.error(f"FFmpeg scene rendering failed: {result.stderr}")
            return SceneRenderResult(
                success=False,
                error=f"FFmpeg error: {result.stderr}"
            )

        return SceneRenderResult(success=True, output_path=request.output_path)

    except Exception as e:
        logger.error(f"Scene rendering failed: {e}", exc_info=True)
        return SceneRenderResult(success=False, error=str(e))
