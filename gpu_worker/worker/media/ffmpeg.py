"""Small, checked FFmpeg/ffprobe contracts used by the GPU worker."""

from __future__ import annotations

import json
import math
import subprocess
import time
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable


def ffprobe_command(path: Path) -> list[str]:
    return [
        "ffprobe", "-v", "error", "-of", "json", "-show_entries",
        "format=duration:stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,nb_frames,sample_rate,channels",
        str(path),
    ]


def normalize_video_command(
    source: Path, output: Path, duration_seconds: int | None = None
) -> list[str]:
    command = ["ffmpeg", "-y"]
    if duration_seconds is not None:
        command += ["-stream_loop", "-1"]
    command += ["-i", str(source)]
    if duration_seconds is not None:
        command += ["-t", str(duration_seconds)]
    return command + [
        "-an", "-r", "25", "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", str(output)
    ]


def normalize_audio_command(source: Path, output: Path, duration_seconds: int) -> list[str]:
    return [
        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(source), "-t",
        str(duration_seconds), "-af", "aresample=async=1:first_pts=0", "-vn",
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(output),
    ]


def normalize_voice_reference_command(source: Path, output: Path) -> list[str]:
    return [
        "ffmpeg", "-y", "-i", str(source), "-vn", "-ac", "1", "-ar", "24000",
        "-c:a", "pcm_s16le", str(output),
    ]


def extract_preview_command(source: Path, output: Path) -> list[str]:
    return [
        "ffmpeg", "-y", "-i", str(source),
        "-vf",
        "select=eq(n\\,0),scale=540:960:force_original_aspect_ratio=decrease,"
        "pad=540:960:(ow-iw)/2:(oh-ih)/2",
        "-frames:v", "1", "-q:v", "2", str(output),
    ]


def extract_video_segment_command(
    source: Path, output: Path, start_seconds: float, duration_seconds: float
) -> list[str]:
    return [
        "ffmpeg", "-y", "-ss", _seconds(start_seconds), "-i", str(source), "-t",
        _seconds(duration_seconds), "-an", "-vf", "fps=25", "-c:v", "libx264",
        "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(output),
    ]


def extract_audio_segment_command(
    source: Path, output: Path, start_seconds: float, duration_seconds: float
) -> list[str]:
    return [
        "ffmpeg", "-y", "-ss", _seconds(start_seconds), "-i", str(source), "-t",
        _seconds(duration_seconds), "-vn", "-ac", "1", "-ar", "16000", "-c:a",
        "pcm_s16le", str(output),
    ]


def concat_command(concat_file: Path, output: Path) -> list[str]:
    return ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(output)]


def _seconds(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


def run_checked(
    command: list[str],
    *,
    run: Callable[..., Any] = subprocess.run,
) -> Any:
    try:
        completed = run(
            command,
            shell=False,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        raise RuntimeError(f"command could not start ({command[0]}): {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "no command output").strip()
        raise RuntimeError(
            f"{command[0]} exited {completed.returncode}: {detail[-2000:]}"
        )
    return completed


def render_timeout_seconds(expected_duration_ms: int) -> int:
    return min(1200, max(120, math.ceil(expected_duration_ms / 1000 * 8)))


def run_interruptible(
    command: list[str],
    *,
    timeout_seconds: int,
    cancel_check: Callable[[], bool] | None = None,
    stage: str = "ffmpeg",
    expected_duration_ms: int | None = None,
    popen: Callable[..., Any] = subprocess.Popen,
) -> subprocess.CompletedProcess[str]:
    started = time.monotonic()
    try:
        process = popen(
            command,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError as exc:
        raise RuntimeError(f"{stage} could not start: {exc}") from exc

    while process.poll() is None:
        reason = None
        if cancel_check is not None and cancel_check():
            reason = "cancelled"
        elif time.monotonic() - started >= timeout_seconds:
            reason = f"timed out after {timeout_seconds}s"
        if reason is not None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            duration = (
                f", expected_duration_ms={expected_duration_ms}"
                if expected_duration_ms is not None
                else ""
            )
            raise RuntimeError(f"{stage} {reason}{duration}")
        time.sleep(0.1)

    stdout, stderr = process.communicate()
    if process.returncode != 0:
        detail = (stderr or stdout or "no command output").strip()[-2000:]
        raise RuntimeError(f"{stage} exited {process.returncode}: {detail}")
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def probe_media(
    path: Path, *, run: Callable[..., Any] = subprocess.run
) -> dict[str, Any]:
    completed = run_checked(ffprobe_command(path), run=run)
    try:
        return json.loads(completed.stdout)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"ffprobe returned invalid JSON for {path.name}: {exc}") from exc


def validate_segment_probe(
    probe: dict[str, Any],
    *,
    expected_frames: int,
    expected_duration_ms: int,
    tolerance_ms: int = 40,
    frame_tolerance: int = 0,
    require_audio: bool = False,
) -> dict[str, int]:
    streams = probe.get("streams", [])
    videos = [stream for stream in streams if stream.get("codec_type") == "video"]
    if len(videos) != 1:
        raise ValueError("segment must contain exactly one video stream")
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
    if has_audio and not require_audio:
        raise ValueError("segment must not contain an audio stream")
    if require_audio and not has_audio:
        raise ValueError("segment must contain an audio stream")
    video = videos[0]
    frame_rate = video.get("r_frame_rate") or video.get("avg_frame_rate", "0/1")
    if Fraction(frame_rate) != 25:
        raise ValueError("segment video must be 25fps")
    frames = int(video.get("nb_frames", -1))
    if abs(frames - expected_frames) > frame_tolerance:
        raise ValueError(f"segment frame count mismatch: {frames} != {expected_frames}")
    duration_ms = round(float(probe.get("format", {}).get("duration", -1)) * 1000)
    if abs(duration_ms - expected_duration_ms) > tolerance_ms:
        raise ValueError(f"segment duration mismatch: {duration_ms}ms != {expected_duration_ms}ms")
    return {"frames": frames, "duration_ms": duration_ms, "fps": 25}


def validate_audio_probe(
    probe: dict[str, Any], *, expected_duration_ms: int, tolerance_ms: int = 40
) -> dict[str, int]:
    streams = probe.get("streams", [])
    audio = [stream for stream in streams if stream.get("codec_type") == "audio"]
    if len(audio) != 1 or any(stream.get("codec_type") == "video" for stream in streams):
        raise ValueError("audio segment must contain exactly one audio stream and no video")
    if int(audio[0].get("sample_rate", 0)) != 16_000 or int(audio[0].get("channels", 0)) != 1:
        raise ValueError("audio segment must be 16000Hz mono")
    duration_ms = round(float(probe.get("format", {}).get("duration", -1)) * 1000)
    if abs(duration_ms - expected_duration_ms) > tolerance_ms:
        raise ValueError(f"audio duration mismatch: {duration_ms}ms != {expected_duration_ms}ms")
    return {"sample_rate": 16_000, "channels": 1, "duration_ms": duration_ms}
