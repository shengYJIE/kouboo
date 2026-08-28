"""Bounded, sequential LstmSync benchmark for the RTX 5090 P0 bundle."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any, Callable

from ..capabilities.lipsync.lstmsync_adapter import create_lstmsync_runner
from ..capabilities.lipsync.pipeline import (
    execute_segmented_lipsync,
    validate_author_output_probe,
)
from ..media.ffmpeg import (
    normalize_audio_command,
    normalize_video_command,
    probe_media,
    run_checked,
    validate_audio_probe,
    validate_segment_probe,
)

DEFAULT_DURATIONS_MINUTES = (1, 3, 5, 10)
DEFAULT_STARTUP_MODES = ("cold", "hot")
STARTUP_LABELS = {
    "cold": "cold_runner_resident_model",
    "hot": "hot_same_runner_resident_model",
}


@dataclass(frozen=True)
class BenchmarkConfig:
    video_path: Path
    audio_path: Path
    weights_path: Path
    hubert_path: Path
    checkpoints_path: Path
    output_dir: Path
    batch_size: int = 16
    durations_minutes: tuple[int, ...] = DEFAULT_DURATIONS_MINUTES
    startup_modes: tuple[str, ...] = DEFAULT_STARTUP_MODES


def normalized_video_command(source: Path, output: Path, duration_seconds: int) -> list[str]:
    return normalize_video_command(source, output, duration_seconds)


def normalized_audio_command(source: Path, output: Path, duration_seconds: int) -> list[str]:
    return normalize_audio_command(source, output, duration_seconds)


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _file_evidence(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    return {
        "path": str(resolved),
        "size_bytes": resolved.stat().st_size,
        "sha256": sha256_file(resolved),
    }


def _unknown_resources() -> dict[str, Any]:
    return {
        "scope": "benchmark process lifetime; null means unavailable",
        "process_peak_rss_bytes": None,
        "cuda_peak_allocated_bytes": None,
        "cuda_peak_reserved_bytes": None,
        "gpu_used_mib": None,
        "gpu_free_mib": None,
        "gpu_utilization_percent": None,
    }


def collect_resource_evidence() -> dict[str, Any]:
    evidence = _unknown_resources()
    try:
        import resource

        peak = int(getattr(resource, "getrusage")(getattr(resource, "RUSAGE_SELF")).ru_maxrss)
        evidence["process_peak_rss_bytes"] = peak if platform.system() == "Darwin" else peak * 1024
    except (ImportError, OSError, ValueError):
        pass
    torch = sys.modules.get("torch")
    try:
        if torch is not None and torch.cuda.is_available():
            evidence["cuda_peak_allocated_bytes"] = int(torch.cuda.max_memory_allocated())
            evidence["cuda_peak_reserved_bytes"] = int(torch.cuda.max_memory_reserved())
    except (AttributeError, RuntimeError):
        pass

    # One aggregate sample is enough; the monitor records its peak/minimum/median.
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.free,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if result.returncode == 0:
            first_line = next(
                (line for line in result.stdout.splitlines() if line.strip()),
                "",
            )
            parts = [part.strip() for part in first_line.split(",")]
            if len(parts) == 3:
                evidence["gpu_used_mib"] = float(parts[0])
                evidence["gpu_free_mib"] = float(parts[1])
                evidence["gpu_utilization_percent"] = float(parts[2])
    except (FileNotFoundError, subprocess.TimeoutExpired, ValueError, OSError):
        pass

    return evidence


def failure_report(
    *,
    duration_minutes: int,
    startup_label: str,
    error: str,
    inputs: dict[str, Path],
    wall_clock_seconds: float | None = None,
    resources: dict[str, Any] | None = None,
    batch_size: int = 16,
) -> dict[str, Any]:
    return {
        "schema_version": "2.0",
        "status": "failed",
        "duration_seconds": duration_minutes * 60,
        "batch_size": batch_size,
        "startup_label": startup_label,
        "startup": _startup_facts(startup_label),
        "wall_clock_seconds": wall_clock_seconds,
        "error": error,
        "inputs": {name: _file_evidence(path) for name, path in inputs.items()},
        "normalized_media": None,
        "output": None,
        "segment_count": None,
        "checks": {"performed": False, "frames_ok": None, "duration_ok": None, "black_frames_ok": None},
        "resources": _convert_to_mib_format(resources or _unknown_resources()),
    }


def _startup_facts(label: str) -> dict[str, Any]:
    return {
        "label": label,
        "same_process": True,
        "runner_reused_from_previous_run": label.startswith("hot_"),
        "model_reinitialized_per_segment": False,
        "note": (
            "ONNX and HuBERT are loaded once per runner; hot denotes a same-process "
            "repeat using the resident model objects"
        ),
    }


def _create_runner(
    weights_path: Path,
    hubert_path: Path,
    checkpoints_path: Path,
    batch_size: int,
) -> Any:
    return create_lstmsync_runner(
        weights_path,
        hubert_path,
        checkpoints_path,
        batch_size=batch_size,
    )


@contextmanager
def _controlled_workspace(output_dir: Path):
    if os.name == "nt":
        # Hardware execution is Linux-only; keeping Windows unit-test artifacts in the
        # injected output directory avoids restricted host temp ACLs.
        yield output_dir
        return
    root = Path("/tmp")
    if not root.is_dir():
        raise RuntimeError("controlled /tmp workspace is unavailable")
    workspace = root / f"kouboo-lstmsync-{uuid.uuid4().hex}"
    workspace.mkdir(mode=0o700)
    try:
        yield workspace
    finally:
        shutil.rmtree(workspace)


def _convert_to_mib_format(raw_resources: dict[str, Any]) -> dict[str, Any]:
    """Convert raw byte resources to MiB format required by G1 schema."""
    rss_bytes = raw_resources.get("process_peak_rss_bytes")
    peak_rss_mib = None
    if rss_bytes is not None and isinstance(rss_bytes, (int, float)) and rss_bytes >= 0 and math.isfinite(rss_bytes):
        peak_rss_mib = rss_bytes / (1024 * 1024)

    # GPU: take max of monitor aggregate/native current, allocated bytes, and reserved bytes
    gpu_bytes = None
    cuda_alloc = raw_resources.get("cuda_peak_allocated_bytes")
    cuda_reserved = raw_resources.get("cuda_peak_reserved_bytes")
    cuda_current = raw_resources.get("cuda_current_process_mib")
    gpu_used_mib = raw_resources.get("gpu_used_mib")

    if cuda_alloc is not None and isinstance(cuda_alloc, (int, float)) and cuda_alloc >= 0 and math.isfinite(cuda_alloc):
        gpu_bytes = cuda_alloc

    if cuda_reserved is not None and isinstance(cuda_reserved, (int, float)) and cuda_reserved >= 0 and math.isfinite(cuda_reserved):
        gpu_bytes = max(gpu_bytes, cuda_reserved) if gpu_bytes is not None else cuda_reserved

    if cuda_current is not None and isinstance(cuda_current, (int, float)) and cuda_current >= 0 and math.isfinite(cuda_current):
        cuda_current_bytes = cuda_current * 1024 * 1024
        gpu_bytes = max(gpu_bytes, cuda_current_bytes) if gpu_bytes is not None else cuda_current_bytes

    if gpu_used_mib is not None and isinstance(gpu_used_mib, (int, float)) and gpu_used_mib >= 0 and math.isfinite(gpu_used_mib):
        gpu_used_bytes = gpu_used_mib * 1024 * 1024
        gpu_bytes = max(gpu_bytes, gpu_used_bytes) if gpu_bytes is not None else gpu_used_bytes

    peak_gpu_memory_mib = (gpu_bytes / (1024 * 1024)) if gpu_bytes is not None else None

    minimum_free_gpu_memory_mib = raw_resources.get(
        "minimum_free_gpu_memory_mib",
        raw_resources.get("gpu_free_mib"),
    )
    if (
        isinstance(minimum_free_gpu_memory_mib, bool)
        or not isinstance(minimum_free_gpu_memory_mib, (int, float))
        or minimum_free_gpu_memory_mib < 0
        or not math.isfinite(minimum_free_gpu_memory_mib)
    ):
        minimum_free_gpu_memory_mib = None

    utilization_samples = raw_resources.get("gpu_utilization_percent_samples")
    if utilization_samples is None:
        utilization_samples = [raw_resources.get("gpu_utilization_percent")]
    valid_utilization = [
        value
        for value in utilization_samples
        if not isinstance(value, bool)
        and isinstance(value, (int, float))
        and 0 <= value <= 100
        and math.isfinite(value)
    ]
    gpu_utilization_percent_p50 = (
        median(valid_utilization) if valid_utilization else None
    )

    temp_bytes = raw_resources.get("peak_temp_disk_bytes")
    peak_temp_disk_mib = None
    if temp_bytes is not None and isinstance(temp_bytes, (int, float)) and temp_bytes >= 0 and math.isfinite(temp_bytes):
        peak_temp_disk_mib = temp_bytes / (1024 * 1024)

    return {
        "peak_gpu_memory_mib": peak_gpu_memory_mib,
        "minimum_free_gpu_memory_mib": minimum_free_gpu_memory_mib,
        "gpu_utilization_percent_p50": gpu_utilization_percent_p50,
        "peak_rss_mib": peak_rss_mib,
        "peak_temp_disk_mib": peak_temp_disk_mib,
    }


def _directory_size(path: Path) -> int:
    """Calculate total size of all files in a directory."""
    total = 0
    try:
        for item in path.rglob("*"):
            if item.is_file():
                total += item.stat().st_size
    except (OSError, PermissionError):
        pass
    return total


class _ResourceMonitor:
    """Background monitor that samples resources throughout execution."""

    def __init__(self, workspace: Path, resource_sampler: Callable[[], dict[str, Any]]):
        self.workspace = workspace
        self.resource_sampler = resource_sampler
        self.peak_rss_bytes = 0
        self.peak_gpu_bytes = 0
        self.minimum_free_gpu_mib: float | None = None
        self.gpu_utilization_samples: list[float] = []
        self.peak_disk_bytes = 0
        self.running = False
        self.thread = None

    def _sample_loop(self):
        while self.running:
            self._sample_once()
            time.sleep(0.1)  # Sample every 100ms
        # Final sample at stop
        self._sample_once()

    def _sample_once(self):
        evidence = self.resource_sampler()

        # Track RSS
        rss = evidence.get("process_peak_rss_bytes")
        if rss is not None and isinstance(rss, (int, float)) and rss >= 0:
            self.peak_rss_bytes = max(self.peak_rss_bytes, rss)

        # Track GPU: combine allocator peak, reserved peak, and current process memory
        cuda_alloc = evidence.get("cuda_peak_allocated_bytes")
        cuda_reserved = evidence.get("cuda_peak_reserved_bytes")
        cuda_current_mib = evidence.get("cuda_current_process_mib")
        gpu_used_mib = evidence.get("gpu_used_mib")

        if cuda_alloc is not None and isinstance(cuda_alloc, (int, float)) and cuda_alloc >= 0:
            self.peak_gpu_bytes = max(self.peak_gpu_bytes, cuda_alloc)

        if cuda_reserved is not None and isinstance(cuda_reserved, (int, float)) and cuda_reserved >= 0:
            self.peak_gpu_bytes = max(self.peak_gpu_bytes, cuda_reserved)

        if cuda_current_mib is not None and isinstance(cuda_current_mib, (int, float)) and cuda_current_mib >= 0:
            cuda_current_bytes = cuda_current_mib * 1024 * 1024
            self.peak_gpu_bytes = max(self.peak_gpu_bytes, cuda_current_bytes)

        if gpu_used_mib is not None and isinstance(gpu_used_mib, (int, float)) and gpu_used_mib >= 0:
            self.peak_gpu_bytes = max(
                self.peak_gpu_bytes,
                gpu_used_mib * 1024 * 1024,
            )

        gpu_free_mib = evidence.get("gpu_free_mib")
        if gpu_free_mib is not None and isinstance(gpu_free_mib, (int, float)) and gpu_free_mib >= 0:
            self.minimum_free_gpu_mib = (
                gpu_free_mib
                if self.minimum_free_gpu_mib is None
                else min(self.minimum_free_gpu_mib, gpu_free_mib)
            )

        gpu_utilization = evidence.get("gpu_utilization_percent")
        if (
            gpu_utilization is not None
            and isinstance(gpu_utilization, (int, float))
            and 0 <= gpu_utilization <= 100
        ):
            self.gpu_utilization_samples.append(float(gpu_utilization))

        # Track workspace disk usage
        disk_usage = _directory_size(self.workspace)
        self.peak_disk_bytes = max(self.peak_disk_bytes, disk_usage)

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._sample_loop, daemon=True)
        self.thread.start()

    def stop(self) -> dict[str, Any]:
        self.running = False
        if self.thread is not None:
            self.thread.join(timeout=2)

        return {
            "process_peak_rss_bytes": self.peak_rss_bytes if self.peak_rss_bytes > 0 else None,
            "cuda_peak_allocated_bytes": self.peak_gpu_bytes if self.peak_gpu_bytes > 0 else None,
            "minimum_free_gpu_memory_mib": self.minimum_free_gpu_mib,
            "gpu_utilization_percent_samples": self.gpu_utilization_samples,
            "peak_temp_disk_bytes": self.peak_disk_bytes if self.peak_disk_bytes > 0 else None,
        }


def _check_black_frames(output_path: Path, run: Callable[..., Any]) -> None:
    """Run FFmpeg blackdetect and raise if any black intervals detected."""
    command = [
        "ffmpeg",
        "-i", str(output_path),
        "-vf", "blackdetect=d=0.1:pix_th=0.10",
        "-f", "null",
        "-"
    ]

    # Use run_checked to ensure nonzero exit is handled consistently
    result = run_checked(command, run=run)

    # Treat any valid black_start: interval in stderr as black detection
    if "black_start:" in result.stderr:
        raise RuntimeError("black frames detected in output video")


def _run_one(
    config: BenchmarkConfig,
    *,
    duration_minutes: int,
    startup_label: str,
    runner: Any,
    run: Callable[..., Any],
    probe: Callable[[Path], dict[str, Any]],
    clock: Callable[[], float],
    resource_sampler: Callable[[], dict[str, Any]],
    started: float | None = None,
) -> dict[str, Any]:
    duration_seconds = duration_minutes * 60
    started = clock() if started is None else started
    inputs = {
        "video": config.video_path,
        "audio": config.audio_path,
        "weights": config.weights_path,
    }
    monitor = None
    elapsed_seconds = None  # Sample once and reuse
    try:
        with _controlled_workspace(config.output_dir) as workspace:
            # Start resource monitoring
            monitor = _ResourceMonitor(workspace, resource_sampler)
            monitor.start()

            normalized_video = workspace / "normalized-video.mp4"
            normalized_audio = workspace / "normalized-audio.wav"
            controlled_output = workspace / "joined-result.mp4"
            run_checked(
                normalized_video_command(
                    config.video_path, normalized_video, duration_seconds
                ),
                run=run,
            )
            run_checked(
                normalized_audio_command(
                    config.audio_path, normalized_audio, duration_seconds
                ),
                run=run,
            )
            video_probe = probe(normalized_video)
            audio_probe = probe(normalized_audio)
            validate_segment_probe(
                video_probe,
                expected_frames=duration_seconds * 25,
                expected_duration_ms=duration_seconds * 1000,
            )
            validate_audio_probe(
                audio_probe, expected_duration_ms=duration_seconds * 1000
            )
            normalized_evidence = {
                "video": {**_file_evidence(normalized_video), "media": video_probe},
                "audio": {**_file_evidence(normalized_audio), "media": audio_probe},
            }
            pipeline = execute_segmented_lipsync(
                normalized_video=normalized_video,
                normalized_audio=normalized_audio,
                duration_ms=duration_seconds * 1000,
                workspace=workspace,
                output_path=controlled_output,
                weights_path=config.weights_path,
                hubert_path=config.hubert_path,
                checkpoints_path=config.checkpoints_path,
                runner=runner,
                run=run,
                probe=probe,
            )
            final_path = config.output_dir / (
                f"result-{duration_minutes:02d}m-{startup_label}.mp4"
            )
            shutil.copyfile(controlled_output, final_path)
            final_probe = probe(final_path)
            validate_author_output_probe(
                final_probe,
                expected_frames=duration_seconds * 25,
                expected_duration_ms=duration_seconds * 1000,
                segment_count=pipeline["segment_count"],
            )

            # Check for black frames
            _check_black_frames(final_path, run)

            # Stop monitoring and collect peak resources
            raw_resources = monitor.stop()
            monitor = None

            output_evidence = {**_file_evidence(final_path), "media": final_probe}

        # Sample elapsed time once after controlled run completes
        elapsed_seconds = round(clock() - started, 6)

        # Build success report
        success_report = {
            "schema_version": "2.0",
            "status": "passed",
            "duration_seconds": duration_seconds,
            "batch_size": config.batch_size,
            "startup_label": startup_label,
            "startup": _startup_facts(startup_label),
            "wall_clock_seconds": elapsed_seconds,
            "error": None,
            "inputs": {name: _file_evidence(path) for name, path in inputs.items()},
            "normalized_media": normalized_evidence,
            "output": output_evidence,
            "segment_count": pipeline["segment_count"],
            "segments": pipeline["segments"],
            "checks": {
                "performed": pipeline["checks"]["performed"],
                "frames_ok": pipeline["checks"]["frames_ok"],
                "duration_ok": pipeline["checks"]["duration_ok"],
                "black_frames_ok": True,
            },
            "checks_detail": pipeline["checks"],
            "resources": _convert_to_mib_format(raw_resources),
        }

        # Validate G1 contract before returning success
        if not _is_valid_success(success_report):
            resources = success_report["resources"]
            missing = [k for k in [
                "peak_gpu_memory_mib",
                "minimum_free_gpu_memory_mib",
                "gpu_utilization_percent_p50",
                "peak_rss_mib",
                "peak_temp_disk_mib",
            ]
                      if resources.get(k) is None]
            raise RuntimeError(f"incomplete resource evidence: {', '.join(missing) if missing else 'validation failed'}")

        return success_report
    except Exception as exc:
        # Sample elapsed time here if not already sampled (failure before controlled run completed)
        if elapsed_seconds is None:
            elapsed_seconds = round(clock() - started, 6)

        if monitor is not None:
            raw_resources = monitor.stop()
        else:
            raw_resources = resource_sampler()
        return failure_report(
            duration_minutes=duration_minutes,
            startup_label=startup_label,
            error=f"{type(exc).__name__}: {exc}",
            inputs=inputs,
            wall_clock_seconds=elapsed_seconds,
            resources=raw_resources,
            batch_size=config.batch_size,
        )


def run_benchmarks(
    config: BenchmarkConfig,
    *,
    run: Callable[..., Any] = subprocess.run,
    probe: Callable[[Path], dict[str, Any]] | None = None,
    runner_factory: Callable[[Path, Path, Path, int], Any] = _create_runner,
    clock: Callable[[], float] = time.perf_counter,
    resource_sampler: Callable[[], dict[str, Any]] = collect_resource_evidence,
) -> list[tuple[Path, dict[str, Any]]]:
    probe = probe or (lambda path: probe_media(path, run=run))
    reports: list[tuple[Path, dict[str, Any]]] = []
    inputs = {
        "video": config.video_path,
        "audio": config.audio_path,
        "weights": config.weights_path,
    }
    for duration in config.durations_minutes:
        runner = None
        runner_error: Exception | None = None
        runner_started = clock()
        try:
            runner = runner_factory(
                config.weights_path,
                config.hubert_path,
                config.checkpoints_path,
                config.batch_size,
            )
        except Exception as exc:
            runner_error = exc
        for mode in config.startup_modes:
            label = STARTUP_LABELS[mode]
            if runner_error is not None:
                report = failure_report(
                    duration_minutes=duration,
                    startup_label=label,
                    error=f"runner initialization failed: {type(runner_error).__name__}: {runner_error}",
                    inputs=inputs,
                    resources=resource_sampler(),
                    batch_size=config.batch_size,
                )
            else:
                report = _run_one(
                    config,
                    duration_minutes=duration,
                    startup_label=label,
                    runner=runner,
                    run=run,
                    probe=probe,
                    clock=clock,
                    resource_sampler=resource_sampler,
                    started=runner_started if mode == "cold" else None,
                )
            report_path = config.output_dir / f"duration-{duration:02d}m-{mode}.json"
            report_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            reports.append((report_path, report))
    return reports


def _validate_config(config: BenchmarkConfig) -> None:
    for label, path in (
        ("video", config.video_path),
        ("audio", config.audio_path),
        ("weights", config.weights_path),
    ):
        if not path.is_file():
            raise FileNotFoundError(f"{label} path does not exist: {path.resolve()}")
    if not config.hubert_path.is_dir():
        raise FileNotFoundError(
            f"HuBERT model directory does not exist: {config.hubert_path.resolve()}"
        )
    if not config.checkpoints_path.is_dir():
        raise FileNotFoundError(
            f"author checkpoints directory does not exist: {config.checkpoints_path.resolve()}"
        )
    if not config.durations_minutes or any(
        value <= 0 or value > 10 for value in config.durations_minutes
    ):
        raise ValueError("durations must be positive whole minutes no greater than 10")
    if config.batch_size not in (16, 24, 32):
        raise ValueError("batch size must be 16, 24, or 32")
    if not config.startup_modes or any(
        mode not in STARTUP_LABELS for mode in config.startup_modes
    ):
        raise ValueError("startup modes must contain cold and/or hot")
    if "hot" in config.startup_modes and (
        "cold" not in config.startup_modes
        or config.startup_modes.index("hot") < config.startup_modes.index("cold")
    ):
        raise ValueError("hot requires cold earlier in the same benchmark command")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--hubert-model", type=Path, required=True)
    parser.add_argument("--checkpoints", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, choices=(16, 24, 32), default=16)
    parser.add_argument(
        "--durations", type=int, nargs="+", default=list(DEFAULT_DURATIONS_MINUTES)
    )
    parser.add_argument(
        "--startup-modes",
        nargs="+",
        choices=tuple(STARTUP_LABELS),
        default=list(DEFAULT_STARTUP_MODES),
    )
    args = parser.parse_args(argv)
    config = BenchmarkConfig(
        video_path=args.video,
        audio_path=args.audio,
        weights_path=args.weights,
        hubert_path=args.hubert_model,
        checkpoints_path=args.checkpoints,
        output_dir=args.output_dir,
        batch_size=args.batch_size,
        durations_minutes=tuple(args.durations),
        startup_modes=tuple(args.startup_modes),
    )
    try:
        _validate_config(config)
        config.output_dir.mkdir(parents=True, exist_ok=True)
        reports = run_benchmarks(config)
        ok = bool(reports) and all(_is_valid_success(report) for _, report in reports)
        print(
            json.dumps(
                {
                    "schema_version": "2.0",
                    "ok": ok,
                    "reports": [str(path.resolve()) for path, _ in reports],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if ok else 1
    except (FileNotFoundError, OSError, ValueError) as exc:
        print(
            json.dumps(
                {"schema_version": "2.0", "ok": False, "error": str(exc)},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1


def _is_valid_success(report: dict[str, Any]) -> bool:
    """Validate that a report meets the G1 success criteria."""
    if report["status"] != "passed":
        return False
    if report.get("batch_size") not in (16, 24, 32):
        return False

    checks = report.get("checks", {})
    required_checks = ["performed", "frames_ok", "duration_ok", "black_frames_ok"]
    if not all(checks.get(k) is True for k in required_checks):
        return False

    output = report.get("output", {})
    if not output.get("sha256"):
        return False

    resources = report.get("resources", {})
    for key in [
        "peak_gpu_memory_mib",
        "minimum_free_gpu_memory_mib",
        "gpu_utilization_percent_p50",
        "peak_rss_mib",
        "peak_temp_disk_mib",
    ]:
        val = resources.get(key)
        # Explicitly reject bool before checking numeric types
        if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0 or not math.isfinite(val):
            return False

    return True


if __name__ == "__main__":
    raise SystemExit(main())
