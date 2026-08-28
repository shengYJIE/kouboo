"""Generate tiny synthetic video/audio fixtures at test runtime with FFmpeg.

This module provides deterministic synthetic media generation without committing binaries.
All functions use argument-array FFmpeg calls with checked return codes.
"""

import subprocess
from pathlib import Path


def generate_test_video(
    output_path: Path,
    duration_ms: int,
    width: int = 640,
    height: int = 480,
    fps: float = 25.0,
    with_audio: bool = False,
    color: str = "blue"
) -> Path:
    """Generate a tiny solid-color test video.

    Args:
        output_path: Output video path
        duration_ms: Video duration in milliseconds
        width: Video width in pixels
        height: Video height in pixels
        fps: Frames per second
        with_audio: Include silent audio track
        color: Color name (red, blue, green, etc.)

    Returns:
        Path to the generated video

    Raises:
        RuntimeError: If ffmpeg fails
    """
    duration_s = duration_ms / 1000.0

    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"color=c={color}:s={width}x{height}:d={duration_s}:r={fps}",
    ]

    if with_audio:
        cmd.extend([
            "-f", "lavfi",
            "-i", f"anullsrc=r=16000:cl=mono:d={duration_s}",
        ])

    cmd.extend([
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "ultrafast",
    ])

    if with_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "32k"])
    else:
        cmd.append("-an")

    cmd.append(str(output_path))

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr}")

    return output_path


def generate_test_audio(
    output_path: Path,
    duration_ms: int,
    sample_rate: int = 16000,
    channels: int = 1,
    frequency: int = 440
) -> Path:
    """Generate a tiny test audio file with a sine wave.

    Args:
        output_path: Output audio path
        duration_ms: Audio duration in milliseconds
        sample_rate: Sample rate in Hz
        channels: Number of audio channels
        frequency: Sine wave frequency in Hz

    Returns:
        Path to the generated audio

    Raises:
        RuntimeError: If ffmpeg fails
    """
    duration_s = duration_ms / 1000.0

    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"sine=frequency={frequency}:duration={duration_s}:sample_rate={sample_rate}",
        "-ac", str(channels),
        str(output_path)
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr}")

    return output_path


def generate_blurry_video(
    output_path: Path,
    duration_ms: int,
    blur_amount: int = 20,
    width: int = 640,
    height: int = 480
) -> Path:
    """Generate a blurry test video.

    Args:
        output_path: Output video path
        duration_ms: Video duration in milliseconds
        blur_amount: Blur kernel size (higher = blurrier)
        width: Video width
        height: Video height

    Returns:
        Path to the generated video
    """
    duration_s = duration_ms / 1000.0

    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"color=c=gray:s={width}x{height}:d={duration_s}:r=25",
        "-vf", f"boxblur={blur_amount}:{blur_amount}",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "ultrafast",
        "-an",
        str(output_path)
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr}")

    return output_path


def ffprobe_json(video_path: Path) -> dict:
    """Run ffprobe and return JSON output.

    Args:
        video_path: Path to video file

    Returns:
        Parsed JSON from ffprobe

    Raises:
        RuntimeError: If ffprobe fails
    """
    cmd = [
        "ffprobe",
        "-v", "error",
        "-of", "json",
        "-show_entries", "stream=codec_type,codec_name,pix_fmt,duration:format=duration",
        str(video_path)
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr}")

    import json
    return json.loads(result.stdout)


def stream_types(probe_result: dict) -> set:
    """Extract stream types from ffprobe JSON.

    Args:
        probe_result: ffprobe JSON output

    Returns:
        Set of stream types (e.g., {'video', 'audio'})
    """
    streams = probe_result.get("streams", [])
    return {stream.get("codec_type") for stream in streams if stream.get("codec_type")}


def media_duration(probe_result: dict) -> float:
    """Extract media duration in seconds from ffprobe JSON.

    Args:
        probe_result: ffprobe JSON output

    Returns:
        Duration in seconds
    """
    # Try format duration first
    format_duration = probe_result.get("format", {}).get("duration")
    if format_duration:
        return float(format_duration)

    # Fall back to first stream duration
    streams = probe_result.get("streams", [])
    if streams and "duration" in streams[0]:
        return float(streams[0]["duration"])

    return 0.0
