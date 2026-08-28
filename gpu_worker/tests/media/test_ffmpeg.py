import subprocess
from unittest.mock import Mock

import pytest

from worker.media.ffmpeg import (
    extract_preview_command,
    render_timeout_seconds,
    run_interruptible,
)


def test_extract_preview_command_scales_first_frame_to_portrait_cover(tmp_path):
    assert extract_preview_command(
        tmp_path / "final.mp4", tmp_path / "preview.jpg"
    ) == [
        "ffmpeg",
        "-y",
        "-i",
        str(tmp_path / "final.mp4"),
        "-vf",
        "select=eq(n\\,0),scale=540:960:force_original_aspect_ratio=decrease,"
        "pad=540:960:(ow-iw)/2:(oh-ih)/2",
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(tmp_path / "preview.jpg"),
    ]


def test_render_timeout_is_duration_times_eight_clamped():
    assert render_timeout_seconds(10_000) == 120
    assert render_timeout_seconds(73_000) == 584
    assert render_timeout_seconds(600_000) == 1200


def test_run_interruptible_terminates_cancelled_process():
    process = Mock()
    process.poll.return_value = None
    process.wait.return_value = 0

    with pytest.raises(RuntimeError, match="storyboard cancelled"):
        run_interruptible(
            ["ffmpeg", "-version"],
            timeout_seconds=120,
            cancel_check=lambda: True,
            stage="storyboard",
            popen=lambda *_args, **_kwargs: process,
        )

    process.terminate.assert_called_once()
    process.kill.assert_not_called()


def test_run_interruptible_kills_process_that_ignores_timeout(monkeypatch):
    process = Mock()
    process.poll.return_value = None
    process.wait.side_effect = [subprocess.TimeoutExpired("ffmpeg", 5), 0]
    times = iter((0.0, 121.0))
    monkeypatch.setattr("worker.media.ffmpeg.time.monotonic", lambda: next(times))

    with pytest.raises(
        RuntimeError,
        match="storyboard timed out after 120s, expected_duration_ms=10000",
    ):
        run_interruptible(
            ["ffmpeg", "-version"],
            timeout_seconds=120,
            stage="storyboard",
            expected_duration_ms=10_000,
            popen=lambda *_args, **_kwargs: process,
        )

    process.terminate.assert_called_once()
    process.kill.assert_called_once()
