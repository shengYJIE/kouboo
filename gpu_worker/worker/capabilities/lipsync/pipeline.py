"""Lazy planning and sequential, on-disk LstmSync segment execution."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from .chunker import Chunk, iter_chunks
from .lstmsync_adapter import LstmSyncRequest, run_lstmsync
from ...media.ffmpeg import (
    concat_command,
    extract_audio_segment_command,
    extract_video_segment_command,
    probe_media,
    run_checked,
    validate_audio_probe,
    validate_segment_probe,
)


class LipsyncCancelled(RuntimeError):
    """Raised when lipsync is cooperatively cancelled at a segment boundary"""
    pass


@dataclass(frozen=True)
class SegmentJob:
    chunk: Chunk
    output_path: Path


AUTHOR_TAIL_MAX_MISSING_FRAMES = 4
AUTHOR_TAIL_MAX_MISSING_MS = 200


def validate_author_output_probe(
    media_probe: dict[str, Any],
    *,
    expected_frames: int,
    expected_duration_ms: int,
    segment_count: int = 1,
) -> dict[str, int]:
    frame_allowance = AUTHOR_TAIL_MAX_MISSING_FRAMES * segment_count
    duration_allowance = AUTHOR_TAIL_MAX_MISSING_MS * segment_count
    actual = validate_segment_probe(
        media_probe,
        expected_frames=expected_frames,
        expected_duration_ms=expected_duration_ms,
        tolerance_ms=duration_allowance,
        frame_tolerance=frame_allowance,
        require_audio=True,
    )
    if actual["frames"] > expected_frames:
        raise ValueError(
            f"author output frame count exceeds input: {actual['frames']} > {expected_frames}"
        )
    if actual["duration_ms"] > expected_duration_ms:
        raise ValueError(
            "author output duration exceeds input: "
            f"{actual['duration_ms']}ms > {expected_duration_ms}ms"
        )
    return actual


def iter_segment_jobs(
    duration_ms: int,
    output_dir: Path,
    sentence_boundaries_ms: Iterable[int] = (),
    *,
    max_chunk_ms: int = 60_000,
) -> Iterator[SegmentJob]:
    output_dir = Path(output_dir)
    for chunk in iter_chunks(duration_ms, sentence_boundaries_ms, max_chunk_ms=max_chunk_ms):
        yield SegmentJob(chunk, output_dir / f"segment-{chunk.index:04d}.mp4")


def execute_segmented_lipsync(
    *,
    normalized_video: Path,
    normalized_audio: Path,
    duration_ms: int,
    workspace: Path,
    output_path: Path,
    weights_path: Path,
    hubert_path: Path,
    checkpoints_path: Path,
    runner: Any,
    run: Callable[..., Any],
    probe: Callable[[Path], dict[str, Any]] | None = None,
    max_segment_ms: int = 60_000,
    cancel_check: Callable[[], bool] | None = None,
    progress_update: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Process controlled clips serially; no wrapper-owned frame list is created."""
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    output_path = Path(output_path)
    probe = probe or (lambda path: probe_media(path, run=run))
    cancel_check = cancel_check or (lambda: False)
    segment_outputs: list[Path] = []
    checks: list[dict[str, Any]] = []
    jobs = list(
        iter_segment_jobs(duration_ms, workspace, max_chunk_ms=max_segment_ms)
    )

    for job in jobs:
        if cancel_check():
            raise LipsyncCancelled("Cancelled before segment extraction")

        chunk = job.chunk
        segment_ms = chunk.end_ms - chunk.start_ms
        stem = f"segment-{chunk.index:04d}"
        video_clip = workspace / f"{stem}-input-video.mp4"
        audio_clip = workspace / f"{stem}-input-audio.wav"
        result_clip = workspace / f"{stem}-result.mp4"
        run_checked(
            extract_video_segment_command(
                normalized_video, video_clip, chunk.start_ms / 1000, segment_ms / 1000
            ),
            run=run,
        )
        run_checked(
            extract_audio_segment_command(
                normalized_audio, audio_clip, chunk.start_ms / 1000, segment_ms / 1000
            ),
            run=run,
        )
        video_check = validate_segment_probe(
            probe(video_clip),
            expected_frames=chunk.frame_count,
            expected_duration_ms=segment_ms,
        )
        audio_check = validate_audio_probe(
            probe(audio_clip), expected_duration_ms=segment_ms
        )
        run_lstmsync(
            LstmSyncRequest(
                video_path=video_clip,
                audio_path=audio_clip,
                output_path=result_clip,
                video_fps=25,
                audio_sample_rate=16_000,
                audio_channels=1,
            ),
            weights_path,
            hubert_path,
            checkpoints_path,
            runner_factory=lambda **_kwargs: runner,
        )
        if cancel_check():
            raise LipsyncCancelled("Cancelled after segment completion")

        output_check = validate_author_output_probe(
            probe(result_clip),
            expected_frames=chunk.frame_count,
            expected_duration_ms=segment_ms,
        )
        segment_outputs.append(result_clip)
        checks.append(
            {
                "index": chunk.index,
                "expected_frames": chunk.frame_count,
                "expected_duration_ms": segment_ms,
                "input_video": video_check,
                "input_audio": audio_check,
                "output": output_check,
            }
        )
        video_clip.unlink(missing_ok=True)
        audio_clip.unlink(missing_ok=True)
        if progress_update is not None:
            progress_update(len(segment_outputs), len(jobs))

    if cancel_check():
        raise LipsyncCancelled("Cancelled before concat")

    manifest = workspace / "segments.txt"
    manifest.write_text(
        "".join(f"file '{path.name}'\n" for path in segment_outputs), encoding="utf-8"
    )
    run_checked(concat_command(manifest, output_path), run=run)
    expected_final_frames = round(duration_ms * 25 / 1000)
    final = validate_author_output_probe(
        probe(output_path),
        expected_frames=expected_final_frames,
        expected_duration_ms=duration_ms,
        segment_count=len(segment_outputs),
    )
    missing_frames = expected_final_frames - final["frames"]
    missing_duration_ms = duration_ms - final["duration_ms"]
    return {
        "segment_count": len(segment_outputs),
        "segments": checks,
        "final_media": probe(output_path),
        "checks": {
            "performed": True,
            "frames_ok": missing_frames
            <= len(segment_outputs) * AUTHOR_TAIL_MAX_MISSING_FRAMES,
            "duration_ok": missing_duration_ms
            <= len(segment_outputs) * AUTHOR_TAIL_MAX_MISSING_MS,
            "expected_frames": expected_final_frames,
            "actual_frames": final["frames"],
            "missing_frames": missing_frames,
            "expected_duration_ms": duration_ms,
            "actual_duration_ms": final["duration_ms"],
            "missing_duration_ms": missing_duration_ms,
        },
    }
