import json
from pathlib import Path

from gpu_worker.worker.probes import lstmsync_benchmark


def test_normalization_commands_are_argument_arrays(tmp_path):
    video = lstmsync_benchmark.normalized_video_command(
        Path("source video.mp4"), tmp_path / "video.mp4", 180
    )
    audio = lstmsync_benchmark.normalized_audio_command(
        Path("source audio.wav"), tmp_path / "audio.wav", 180
    )

    assert video[0] == "ffmpeg" and audio[0] == "ffmpeg"
    assert video[-1] == str(tmp_path / "video.mp4")
    assert audio[-1] == str(tmp_path / "audio.wav")
    assert "180" in video and "180" in audio
    assert all(isinstance(arg, str) for arg in video + audio)


def test_default_duration_matrix_is_exact():
    assert lstmsync_benchmark.DEFAULT_DURATIONS_MINUTES == (1, 3, 5, 10)


def test_hot_mode_requires_a_prior_cold_run(tmp_path):
    video, audio, weights, hubert, checkpoints, output = media_paths(tmp_path)
    config = lstmsync_benchmark.BenchmarkConfig(
        video_path=video,
        audio_path=audio,
        weights_path=weights,
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        output_dir=output,
        durations_minutes=(1,),
        startup_modes=("hot",),
    )

    try:
        lstmsync_benchmark._validate_config(config)
    except ValueError as exc:
        assert "hot requires cold" in str(exc)
    else:
        raise AssertionError("hot-only run was mislabeled as a repeat")


def test_failure_report_schema_and_hashing_are_bounded(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"0123456789" * 100)
    reads = []
    real_open = Path.open

    class Reader:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stream.close()

        def read(self, size=-1):
            reads.append(size)
            return self.stream.read(size)

    def open_recording(path, mode="r", *args, **kwargs):
        return Reader(real_open(path, mode, *args, **kwargs))

    monkeypatch.setattr(lstmsync_benchmark.Path, "open", open_recording)
    report = lstmsync_benchmark.failure_report(
        duration_minutes=1, startup_label="cold_runner", error="failed", inputs={"video": source}
    )

    assert report["schema_version"] == "2.0"
    assert report["status"] == "failed"
    assert report["duration_seconds"] == 60
    assert report["checks"] == {
        "performed": False,
        "frames_ok": None,
        "duration_ok": None,
        "black_frames_ok": None,
    }
    assert len(report["inputs"]["video"]["sha256"]) == 64
    assert reads and -1 not in reads


def media_paths(tmp_path):
    video = tmp_path / "video.mp4"
    audio = tmp_path / "audio.wav"
    weights = tmp_path / "256.m.onnx"
    hubert = tmp_path / "hubert"
    checkpoints = tmp_path / "checkpoints"
    output = tmp_path / "reports"
    for path in (video, audio, weights):
        path.write_bytes(path.name.encode())
    hubert.mkdir()
    (hubert / "config.json").write_text('{"hidden_size": 1024}', encoding="utf-8")
    (hubert / "preprocessor_config.json").write_text("{}", encoding="utf-8")
    (hubert / "pytorch_model.bin").write_bytes(b"hubert")
    buffalo = checkpoints / "auxiliary/models/buffalo_l"
    buffalo.mkdir(parents=True)
    (checkpoints / "repair.npy").write_bytes(b"repair")
    (buffalo / "det_10g.onnx").write_bytes(b"detection")
    (buffalo / "2d106det.onnx").write_bytes(b"landmark")

    return video, audio, weights, hubert, checkpoints, output


def test_cli_executes_both_startup_modes_and_can_succeed_without_hardware(
    tmp_path, capsys, monkeypatch
):
    video, audio, weights, hubert, checkpoints, output = media_paths(tmp_path)
    calls = []

    def fake_benchmark(config, **_collaborators):
        calls.append(config)
        reports = []
        for label in ("cold_runner_resident_model", "hot_same_runner_resident_model"):
            report = {
                "schema_version": "2.0",
                "status": "passed",
                "duration_seconds": 60,
                "batch_size": config.batch_size,
                "startup_label": label,
                "wall_clock_seconds": 1.25,
                "inputs": {"video": {"sha256": "a" * 64}, "audio": {"sha256": "b" * 64}},
                "output": {"sha256": "c" * 64, "media": {"format": {"duration": "60.000"}}},
                "segment_count": 1,
                "checks": {"performed": True, "frames_ok": True, "duration_ok": True, "black_frames_ok": True},
                "resources": {
                    "peak_gpu_memory_mib": 100.0,
                    "minimum_free_gpu_memory_mib": 30000.0,
                    "gpu_utilization_percent_p50": 72.0,
                    "peak_rss_mib": 123.0,
                    "peak_temp_disk_mib": 50.0,
                },
                "error": None,
            }
            path = config.output_dir / f"duration-01m-{label}.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            reports.append((path, report))
        return reports

    monkeypatch.setattr(lstmsync_benchmark, "run_benchmarks", fake_benchmark)
    code = lstmsync_benchmark.main(
        [
            "--video",
            str(video),
            "--audio",
            str(audio),
            "--weights",
            str(weights),
            "--hubert-model",
            str(hubert),
            "--checkpoints",
            str(checkpoints),
            "--output-dir",
            str(output),
            "--durations",
            "1",
            "--batch-size",
            "24",
        ]
    )

    assert code == 0
    assert calls
    assert calls[0].batch_size == 24
    reports = sorted(output.glob("duration-*.json"))
    assert len(reports) == 2
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_cli_preserves_failure_json_and_returns_nonzero(tmp_path, capsys, monkeypatch):
    video, audio, weights, hubert, checkpoints, output = media_paths(tmp_path)

    def fake_benchmark(config, **_collaborators):
        report = lstmsync_benchmark.failure_report(
            duration_minutes=1,
            startup_label="cold_runner",
            error="ffmpeg failed",
            inputs={"video": config.video_path, "audio": config.audio_path},
        )
        path = config.output_dir / "duration-01m-cold_runner.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        return [(path, report)]

    monkeypatch.setattr(lstmsync_benchmark, "run_benchmarks", fake_benchmark)
    code = lstmsync_benchmark.main(
        [
            "--video", str(video), "--audio", str(audio), "--weights", str(weights),
            "--hubert-model", str(hubert), "--checkpoints", str(checkpoints),
            "--output-dir", str(output), "--durations", "1",
        ]
    )

    assert code != 0
    report = json.loads((output / "duration-01m-cold_runner.json").read_text())
    assert report["status"] == "failed"
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_run_benchmarks_injects_media_runner_clock_and_resources(tmp_path):
    video, audio, weights, hubert, checkpoints, output = media_paths(tmp_path)
    output.mkdir()
    config = lstmsync_benchmark.BenchmarkConfig(
        video_path=video,
        audio_path=audio,
        weights_path=weights,
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        output_dir=output,
        durations_minutes=(1,),
    )

    def run(command, **kwargs):
        assert kwargs["shell"] is False
        # Handle blackdetect command
        if "blackdetect=d=0.1:pix_th=0.10" in " ".join(command):
            class Black:
                returncode = 0
                stdout = ""
                stderr = ""
            return Black()
        Path(command[-1]).write_bytes(b"generated")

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
        author_output = "input-video" not in path.name and path.name != "normalized-video.mp4"
        return {
            "streams": [
                {
                    "codec_type": "video",
                    "avg_frame_rate": "25/1",
                    "nb_frames": "1496" if author_output else "1500",
                },
                *([] if "video" in path.name and "result" not in path.name else [{"codec_type": "audio"}]),
            ],
            "format": {"duration": "59.853" if author_output else "60.000"},
        }

    class Runner:
        def run(self, _video, _fps25, _silent, _audio, _audio16k, result):
            Path(result).write_bytes(b"runner-output")
            return result

    runner_batch_sizes = []

    def runner_factory(*args):
        runner_batch_sizes.append(args[-1])
        return Runner()

    reports = lstmsync_benchmark.run_benchmarks(
        config,
        run=run,
        probe=probe,
        runner_factory=runner_factory,
        clock=iter([10.0, 11.5, 20.0, 21.0]).__next__,
        resource_sampler=lambda: {
            "process_peak_rss_bytes": 456,
            "cuda_peak_allocated_bytes": 789,
            "cuda_peak_reserved_bytes": None,
            "gpu_used_mib": 1,
            "gpu_free_mib": 30000,
            "gpu_utilization_percent": 72,
        },
    )

    assert len(reports) == 2
    assert all(report["status"] == "passed" for _path, report in reports), [
        report["error"] for _path, report in reports
    ]
    assert {report["startup_label"] for _path, report in reports} == {
        "cold_runner_resident_model",
        "hot_same_runner_resident_model",
    }
    assert all(report["segment_count"] == 1 for _path, report in reports)
    assert runner_batch_sizes == [16]
    assert all(
        report["resources"]["minimum_free_gpu_memory_mib"] == 30000
        and report["resources"]["gpu_utilization_percent_p50"] == 72
        for _path, report in reports
    )
    assert all("face_detector" not in report["inputs"] for _path, report in reports)
    assert all(
        report["segments"][0]["output"]["frames"] == 1496
        and report["segments"][0]["output"]["duration_ms"] == 59_853
        and report["output"]["media"]["streams"][0]["nb_frames"] == "1496"
        and report["output"]["media"]["format"]["duration"] == "59.853"
        for _path, report in reports
    )


def _run_g1_case(
    tmp_path,
    *,
    black_stderr="",
    black_returncode=0,
    injected_resources=None,
    batch_size=16,
):
    tmp_path.mkdir(exist_ok=True)
    video, audio, weights, hubert, checkpoints, output = media_paths(tmp_path)
    output.mkdir()
    config = lstmsync_benchmark.BenchmarkConfig(
        video_path=video, audio_path=audio, weights_path=weights,
        hubert_path=hubert, checkpoints_path=checkpoints, output_dir=output,
        durations_minutes=(1,), startup_modes=("cold",), batch_size=batch_size,
    )
    commands = []
    default_resources = {
        "process_peak_rss_bytes": 456_789_012,
        "cuda_peak_allocated_bytes": 1_234_567_890,
        "cuda_peak_reserved_bytes": 2_000_000_000,
        "cuda_current_process_mib": 1500.0,
        "gpu_used_mib": 1800.0,
        "gpu_free_mib": 30000.0,
        "gpu_utilization_percent": 72.0,
    }

    def run(command, **kwargs):
        commands.append(command)
        if "blackdetect=d=0.1:pix_th=0.10" in " ".join(command):
            class Black:
                returncode = black_returncode
                stdout = ""
                stderr = black_stderr
            return Black()
        out = Path(command[-1])
        if out.name != "-":
            out.write_bytes(b"x" * (50_000 if "video" in out.name else 30_000 if "audio" in out.name else 100_000))
        class Ok:
            returncode, stdout, stderr = 0, "", ""
        return Ok()

    def probe(path):
        path = Path(path)
        if path.suffix == ".wav":
            return {
                "streams": [{"codec_type": "audio", "sample_rate": "16000", "channels": 1}],
                "format": {"duration": "60.000"},
            }
        author_output = "input-video" not in path.name and path.name != "normalized-video.mp4"
        return {
            "streams": [
                {
                    "codec_type": "video",
                    "avg_frame_rate": "25/1",
                    "nb_frames": "1496" if author_output else "1500",
                },
                *([] if "video" in path.name and "result" not in path.name else [{"codec_type": "audio"}]),
            ],
            "format": {"duration": "59.853" if author_output else "60.000"},
        }

    class Runner:
        def run(self, _v, _fps, _s, _a, _a16, result):
            Path(result).write_bytes(b"runner" * 80_000)
            return result

    reports = lstmsync_benchmark.run_benchmarks(
        config, run=run, probe=probe, runner_factory=lambda *_: Runner(), clock=iter([10.0, 11.5]).__next__,
        resource_sampler=lambda: injected_resources if injected_resources is not None else default_resources,
    )
    return reports[0][1], commands


def test_benchmark_report_records_batch_size(tmp_path):
    report, _ = _run_g1_case(tmp_path, batch_size=24)

    assert report["batch_size"] == 24


def test_success_validation_requires_batch_size(tmp_path):
    report, _ = _run_g1_case(tmp_path)
    report.pop("batch_size")

    assert lstmsync_benchmark._is_valid_success(report) is False


def test_collect_resource_evidence_reads_gpu_sample(monkeypatch):
    class Result:
        returncode = 0
        stdout = "1800, 30000, 72\n"

    monkeypatch.setattr(
        lstmsync_benchmark.subprocess,
        "run",
        lambda *_args, **_kwargs: Result(),
    )

    evidence = lstmsync_benchmark.collect_resource_evidence()

    assert evidence["gpu_used_mib"] == 1800
    assert evidence["gpu_free_mib"] == 30000
    assert evidence["gpu_utilization_percent"] == 72


def test_g1_success_contract(tmp_path):
    report, _ = _run_g1_case(tmp_path)
    assert report["status"] == "passed", report.get("error", "")
    assert report["checks"] == {"performed": True, "frames_ok": True, "duration_ok": True, "black_frames_ok": True}
    assert len(report["output"]["sha256"]) == 64
    for key in (
        "peak_gpu_memory_mib",
        "minimum_free_gpu_memory_mib",
        "gpu_utilization_percent_p50",
        "peak_rss_mib",
        "peak_temp_disk_mib",
    ):
        val = report["resources"][key]
        assert isinstance(val, (int, float)) and val >= 0 and val != float("inf") and val == val
    assert report["resources"]["peak_temp_disk_mib"] > 0
    # G1v2: reserved allocator peak (2GB = 1907.35 MiB) should be the maximum
    expected_peak_mib = 2_000_000_000 / (1024 * 1024)
    assert abs(report["resources"]["peak_gpu_memory_mib"] - expected_peak_mib) < 1.0
    assert report["resources"]["minimum_free_gpu_memory_mib"] == 30000.0
    assert report["resources"]["gpu_utilization_percent_p50"] == 72.0


def test_g1_cli_rejects_unavailable_mib(tmp_path, capsys, monkeypatch):
    video, audio, weights, hubert, checkpoints, output = media_paths(tmp_path)
    def fake(config, **_):
        report = {"schema_version": "2.0", "status": "passed", "duration_seconds": 60, "startup_label": "cold_runner",
                  "wall_clock_seconds": 1.25, "inputs": {"video": {"sha256": "a" * 64}, "audio": {"sha256": "b" * 64}},
                  "output": {"sha256": "c" * 64}, "checks": {"performed": True, "frames_ok": True, "duration_ok": True, "black_frames_ok": True},
                  "resources": {"peak_gpu_memory_mib": None, "peak_rss_mib": 123, "peak_temp_disk_mib": 45}}
        path = config.output_dir / "duration-01m-cold_runner.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        return [(path, report)]
    monkeypatch.setattr(lstmsync_benchmark, "run_benchmarks", fake)
    code = lstmsync_benchmark.main(["--video", str(video), "--audio", str(audio), "--weights", str(weights),
                                     "--hubert-model", str(hubert), "--checkpoints", str(checkpoints), "--output-dir", str(output), "--durations", "1"])
    assert code != 0 and json.loads(capsys.readouterr().out)["ok"] is False


def test_g1_cli_rejects_invalid_resource_types(tmp_path, capsys, monkeypatch):
    video, audio, weights, hubert, checkpoints, output = media_paths(tmp_path)
    def fake(config, **_):
        report = {"schema_version": "2.0", "status": "passed", "duration_seconds": 60, "startup_label": "cold_runner",
                  "wall_clock_seconds": 1.25, "inputs": {"video": {"sha256": "a" * 64}, "audio": {"sha256": "b" * 64}},
                  "output": {"sha256": "c" * 64}, "checks": {"performed": True, "frames_ok": True, "duration_ok": True, "black_frames_ok": True},
                  "resources": {"peak_gpu_memory_mib": True, "peak_rss_mib": "invalid", "peak_temp_disk_mib": 45}}
        path = config.output_dir / "duration-01m-cold_runner.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        return [(path, report)]
    monkeypatch.setattr(lstmsync_benchmark, "run_benchmarks", fake)
    code = lstmsync_benchmark.main(["--video", str(video), "--audio", str(audio), "--weights", str(weights),
                                     "--hubert-model", str(hubert), "--checkpoints", str(checkpoints), "--output-dir", str(output), "--durations", "1"])
    assert code != 0 and json.loads(capsys.readouterr().out)["ok"] is False


def test_g1_blackdetect_exact_filter_and_detected_interval_fails(tmp_path):
    report, commands = _run_g1_case(tmp_path / 'clean')
    blackdetect_cmd = [c for c in commands if "blackdetect" in " ".join(c)]
    assert blackdetect_cmd and "blackdetect=d=0.1:pix_th=0.10" in " ".join(blackdetect_cmd[0])

    report_fail, _ = _run_g1_case(tmp_path / 'black', black_stderr="[blackdetect @ 0x00007f8a4c000b80] black_start:10.5 black_end:12.3 black_duration:1.8")
    assert report_fail["status"] == "failed"


def test_g1_blackdetect_nonzero_exit_fails(tmp_path):
    report, _ = _run_g1_case(tmp_path, black_returncode=1)
    assert report["status"] == "failed"


def test_g1_incomplete_resource_evidence_fails_report(tmp_path):
    incomplete = {"process_peak_rss_bytes": 456_789_012, "cuda_peak_allocated_bytes": None, "cuda_peak_reserved_bytes": None, "cuda_current_process_mib": None}
    report, _ = _run_g1_case(tmp_path, injected_resources=incomplete)
    assert report["status"] == "failed"
    assert "resource" in report["error"].lower() or report["resources"]["peak_gpu_memory_mib"] is None


def test_g1_missing_free_or_utilization_fails_report(tmp_path):
    incomplete = {
        "process_peak_rss_bytes": 456_789_012,
        "cuda_peak_allocated_bytes": 1_234_567_890,
        "cuda_peak_reserved_bytes": 2_000_000_000,
        "cuda_current_process_mib": 1500.0,
    }

    report, _ = _run_g1_case(tmp_path, injected_resources=incomplete)

    assert report["status"] == "failed"
    assert report["resources"]["minimum_free_gpu_memory_mib"] is None
    assert report["resources"]["gpu_utilization_percent_p50"] is None
