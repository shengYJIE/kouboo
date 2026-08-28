from pathlib import Path

from gpu_worker.worker.capabilities.lipsync.pipeline import (
    execute_segmented_lipsync,
    iter_segment_jobs,
    validate_author_output_probe,
)
from gpu_worker.worker.media.ffmpeg import (
    concat_command,
    extract_audio_segment_command,
    extract_video_segment_command,
    ffprobe_command,
    normalize_audio_command,
    normalize_video_command,
    run_checked,
    validate_segment_probe,
)


def test_pipeline_produces_jobs_lazily_without_materializing_frames(tmp_path):
    jobs = iter_segment_jobs(600_000, tmp_path, max_chunk_ms=60_000)
    assert not isinstance(jobs, list)
    first = next(jobs)
    assert first.chunk.start_frame == 0
    assert first.output_path.name == "segment-0000.mp4"


def test_ffmpeg_commands_are_argument_arrays_with_25fps_and_no_audio(tmp_path):
    source = tmp_path / "input with spaces.mp4"
    output = tmp_path / "output.mp4"
    command = normalize_video_command(source, output)
    assert isinstance(command, list)
    assert command[0] == "ffmpeg"
    assert str(source) in command
    assert "25" in command
    assert "-an" in command

    audio = normalize_audio_command(source, tmp_path / "audio.wav", 60)
    video_segment = extract_video_segment_command(source, output, 0, 60)
    audio_segment = extract_audio_segment_command(
        tmp_path / "audio.wav", tmp_path / "segment.wav", 0, 60
    )
    assert "16000" in audio and "1" in audio
    filter_index = audio.index("-af")
    assert audio[filter_index + 1] == "aresample=async=1:first_pts=0"
    assert audio.index("-i") < filter_index < len(audio) - 1
    assert "60" in video_segment and "60" in audio_segment
    assert all(isinstance(argument, str) for argument in audio + video_segment + audio_segment)


def test_video_normalization_uses_fast_intermediate_encoding(tmp_path):
    command = normalize_video_command(
        tmp_path / "source.mp4", tmp_path / "normalized.mp4", 60
    )

    preset = command.index("-preset")
    assert command[preset + 1] == "ultrafast"


def test_video_segment_extraction_uses_fast_intermediate_encoding(tmp_path):
    command = extract_video_segment_command(
        tmp_path / "normalized.mp4", tmp_path / "segment.mp4", 0, 60
    )

    preset = command.index("-preset")
    assert command[preset + 1] == "ultrafast"


def test_run_checked_uses_shell_false_and_surfaces_command_error():
    calls = []

    class Completed:
        returncode = 9
        stdout = ""
        stderr = "decoder failed"

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return Completed()

    try:
        run_checked(["ffmpeg", "-i", "controlled.mp4"], run=run)
    except RuntimeError as exc:
        assert "decoder failed" in str(exc)
    else:
        raise AssertionError("nonzero command was accepted")

    assert calls[0][1]["shell"] is False
    assert calls[0][1]["capture_output"] is True


def test_probe_and_concat_command_contracts(tmp_path):
    probe = ffprobe_command(tmp_path / "segment.mp4")
    concat = concat_command(tmp_path / "segments.txt", tmp_path / "joined.mp4")
    assert probe[:4] == ["ffprobe", "-v", "error", "-of"]
    assert "json" in probe
    assert concat[:6] == ["ffmpeg", "-y", "-f", "concat", "-safe", "0"]
    assert concat[-2:] == ["-c", "copy"] or concat[-3] == "-c"


def test_segment_probe_validates_25fps_silent_frame_and_duration_contract():
    probe = {
        "streams": [
            {"codec_type": "video", "avg_frame_rate": "25/1", "nb_frames": "250"},
        ],
        "format": {"duration": "10.000"},
    }
    assert validate_segment_probe(probe, expected_frames=250, expected_duration_ms=10_000)["duration_ms"] == 10_000


def test_segment_probe_rejects_audio_stream():
    probe = {
        "streams": [
            {"codec_type": "video", "avg_frame_rate": "25/1", "nb_frames": "250"},
            {"codec_type": "audio", "sample_rate": "16000", "channels": 1},
        ],
        "format": {"duration": "10.000"},
    }
    try:
        validate_segment_probe(probe, expected_frames=250, expected_duration_ms=10_000)
    except ValueError as exc:
        assert "audio" in str(exc)
    else:
        raise AssertionError("audio stream was accepted")


def test_segmented_pipeline_runs_controlled_clips_sequentially(tmp_path, monkeypatch):
    normalized_video = tmp_path / "normalized-video.mp4"
    normalized_audio = tmp_path / "normalized-audio.wav"
    weights = tmp_path / "256.m.onnx"
    hubert = tmp_path / "hubert"
    checkpoints = tmp_path / "checkpoints"
    for path in (normalized_video, normalized_audio, weights):
        path.write_bytes(path.name.encode())
    hubert.mkdir()
    checkpoints.mkdir()
    active = []
    runner_calls = []
    lstmsync_calls = []
    updates = []

    def command(command, **_kwargs):
        output = Path(command[-1])
        output.write_bytes(b"media")

        class Completed:
            returncode = 0
            stdout = ""
            stderr = ""

        return Completed()

    def probe(path):
        path = Path(path)
        if path.suffix == ".wav":
            return {
                "streams": [{"codec_type": "audio", "sample_rate": "16000", "channels": 1}],
                "format": {"duration": "60.000"},
            }
        joined = path.name == "joined.mp4"
        return {
            "streams": [
                {
                    "codec_type": "video",
                    "avg_frame_rate": "25/1",
                    "nb_frames": "3000" if joined else "1500",
                },
                *([] if "input-video" in path.name else [{"codec_type": "audio"}]),
            ],
            "format": {"duration": "120.000" if joined else "60.000"},
        }

    class Runner:
        def run(self, video, _fps25, _silent, audio, _audio16k, output):
            assert Path(video).name.startswith("segment-000")
            assert Path(audio).name.startswith("segment-000")
            assert not active
            active.append(Path(video).name)
            runner_calls.append((Path(video).name, Path(audio).name))
            Path(output).write_bytes(b"result")
            active.pop()
            return output

    def mock_run_lstmsync(request, human_path, hubert_path, checkpoints_path, **kwargs):
        lstmsync_calls.append((request, human_path, hubert_path, checkpoints_path))
        runner = kwargs.get("runner_factory")(**kwargs)
        output = runner.run(
            request.video_path, "-25fps", "-silent",
            request.audio_path, "-16k", request.output_path
        )
        return {"status": "completed", "output_path": str(output)}

    import gpu_worker.worker.capabilities.lipsync.pipeline as pipeline_module
    monkeypatch.setattr(pipeline_module, "run_lstmsync", mock_run_lstmsync)

    result = execute_segmented_lipsync(
        normalized_video=normalized_video,
        normalized_audio=normalized_audio,
        duration_ms=120_000,
        workspace=tmp_path / "controlled",
        output_path=tmp_path / "controlled" / "joined.mp4",
        weights_path=weights,
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        runner=Runner(),
        run=command,
        probe=probe,
        progress_update=lambda completed, total: updates.append(
            (completed, total)
        ),
    )

    assert result["segment_count"] == 2
    assert updates == [(1, 2), (2, 2)]
    assert len(runner_calls) == 2
    assert len(lstmsync_calls) == 2
    for _req, _human, _hubert, checkpoint_path in lstmsync_calls:
        assert checkpoint_path == checkpoints
    assert result["checks"]["frames_ok"] is True


def test_author_concat_accepts_25fps_cadence_when_average_reflects_tail_loss():
    probe = {
        "streams": [
            {
                "codec_type": "video",
                "r_frame_rate": "25/1",
                "avg_frame_rate": "149600/5987",
                "nb_frames": "4488",
            },
            {"codec_type": "audio"},
        ],
        "format": {"duration": "179.655"},
    }
    result = validate_author_output_probe(
        probe,
        expected_frames=4500,
        expected_duration_ms=180_000,
        segment_count=3,
    )
    assert result["fps"] == 25
    assert result["frames"] == 4488


def test_pipeline_accepts_and_reports_author_tail_window_output(tmp_path, monkeypatch):
    normalized_video = tmp_path / "normalized-video.mp4"
    normalized_audio = tmp_path / "normalized-audio.wav"
    weights = tmp_path / "256.m.onnx"
    hubert = tmp_path / "hubert"
    checkpoints = tmp_path / "checkpoints"
    for path in (normalized_video, normalized_audio, weights):
        path.write_bytes(b"input")
    hubert.mkdir()
    checkpoints.mkdir()

    def command(command, **_kwargs):
        Path(command[-1]).write_bytes(b"media")

        class Completed:
            returncode = 0
            stdout = ""
            stderr = ""

        return Completed()

    def probe(path):
        path = Path(path)
        if path.suffix == ".wav":
            return {
                "streams": [
                    {"codec_type": "audio", "sample_rate": "16000", "channels": 1}
                ],
                "format": {"duration": "5.000"},
            }
        author_output = "result" in path.name or path.name == "joined.mp4"
        return {
            "streams": [
                {
                    "codec_type": "video",
                    "avg_frame_rate": "25/1",
                    "nb_frames": "121" if author_output else "125",
                },
                *([{"codec_type": "audio"}] if author_output else []),
            ],
            "format": {"duration": "4.853" if author_output else "5.000"},
        }

    def mock_run_lstmsync(request, *_paths, **_kwargs):
        request.output_path.write_bytes(b"author-output")
        return {"status": "completed", "output_path": str(request.output_path)}

    import gpu_worker.worker.capabilities.lipsync.pipeline as pipeline_module

    monkeypatch.setattr(pipeline_module, "run_lstmsync", mock_run_lstmsync)
    result = execute_segmented_lipsync(
        normalized_video=normalized_video,
        normalized_audio=normalized_audio,
        duration_ms=5_000,
        workspace=tmp_path / "controlled-tail",
        output_path=tmp_path / "controlled-tail" / "joined.mp4",
        weights_path=weights,
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        runner=object(),
        run=command,
        probe=probe,
    )

    segment = result["segments"][0]
    assert segment["expected_frames"] == 125
    assert segment["expected_duration_ms"] == 5_000
    assert segment["output"] == {"frames": 121, "duration_ms": 4_853, "fps": 25}
    assert result["checks"] == {
        "performed": True,
        "frames_ok": True,
        "duration_ok": True,
        "expected_frames": 125,
        "actual_frames": 121,
        "missing_frames": 4,
        "expected_duration_ms": 5_000,
        "actual_duration_ms": 4_853,
        "missing_duration_ms": 147,
    }


def test_pipeline_cancellation_stops_at_segment_boundary(tmp_path, monkeypatch):
    """Cancellation before second segment raises LipsyncCancelled with exactly one model call"""
    from gpu_worker.worker.capabilities.lipsync.pipeline import LipsyncCancelled

    normalized_video = tmp_path / "normalized-video.mp4"
    normalized_audio = tmp_path / "normalized-audio.wav"
    weights = tmp_path / "256.m.onnx"
    hubert = tmp_path / "hubert"
    checkpoints = tmp_path / "checkpoints"
    for path in (normalized_video, normalized_audio, weights):
        path.write_bytes(b"input")
    hubert.mkdir()
    checkpoints.mkdir()

    lstmsync_calls = []
    cancelled = [False]

    def command(command, **_kwargs):
        Path(command[-1]).write_bytes(b"media")

        class Completed:
            returncode = 0
            stdout = ""
            stderr = ""

        return Completed()

    def probe(path):
        path = Path(path)
        if path.suffix == ".wav":
            return {
                "streams": [{"codec_type": "audio", "sample_rate": "16000", "channels": 1}],
                "format": {"duration": "60.000"},
            }
        return {
            "streams": [
                {"codec_type": "video", "avg_frame_rate": "25/1", "nb_frames": "1500"},
                *([{"codec_type": "audio"}] if "result" in path.name else []),
            ],
            "format": {"duration": "60.000"},
        }

    def mock_run_lstmsync(request, *_paths, **_kwargs):
        lstmsync_calls.append(request.output_path.name)
        request.output_path.write_bytes(b"author-output")
        cancelled[0] = True
        return {"status": "completed", "output_path": str(request.output_path)}

    import gpu_worker.worker.capabilities.lipsync.pipeline as pipeline_module

    monkeypatch.setattr(pipeline_module, "run_lstmsync", mock_run_lstmsync)

    try:
        execute_segmented_lipsync(
            normalized_video=normalized_video,
            normalized_audio=normalized_audio,
            duration_ms=120_000,
            workspace=tmp_path / "cancelled",
            output_path=tmp_path / "cancelled" / "joined.mp4",
            weights_path=weights,
            hubert_path=hubert,
            checkpoints_path=checkpoints,
            runner=object(),
            run=command,
            probe=probe,
            cancel_check=lambda: cancelled[0],
        )
        raise AssertionError("LipsyncCancelled was not raised")
    except LipsyncCancelled:
        pass

    assert len(lstmsync_calls) == 1
    assert not (tmp_path / "cancelled" / "joined.mp4").exists()
