"""Strict, machine-readable preflight for the RTX 5090 author runtime."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Callable

from ..capabilities.lipsync.lstmsync_adapter import (
    AUTHOR_WEIGHTS_FILENAME,
    create_lstmsync_runner,
)
from .runtime_probe import collect_probe, sha256_file

MIN_32GB_CLASS_BYTES = 30 * 1024**3
REPAIR_SHA256 = "9ea50edde851bf3b12aa22d67b6f0db4f2930f3d9b7b3febcbd383e14117bfca"
LANDMARK_2D106_SHA256 = "f001b856447c413801ef5c42091ed0cd516fcd21f2d6b79635b1e733a7109dbf"
DETECTION_SHA256 = "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91"
HUBERT_WEIGHTS_SHA256 = "9cf43abec3f0410ad6854afa4d376c69ccb364b48ddddfd25c4c5aa16398eab0"


def _check(ok: bool, reason: str | None = None, **details: Any) -> dict[str, Any]:
    result = {"ok": bool(ok), **details}
    if not ok and reason:
        result["reason"] = reason
    return result


def _writable_directory(path: Path) -> tuple[bool, str | None]:
    if not path.is_dir():
        return False, "output directory does not exist"
    try:
        with tempfile.NamedTemporaryFile(dir=path, prefix=".p0-write-check-", delete=True):
            pass
    except OSError as exc:
        return False, f"output directory is not writable: {exc}"
    return True, None


def _file_contract(
    path: Path, expected_sha256: str, *, hasher: Callable[[Path], str]
) -> dict[str, Any]:
    resolved = path.resolve()
    if not resolved.is_file():
        return _check(False, "required asset is missing", path=str(resolved))
    try:
        actual = hasher(resolved)
    except OSError as exc:
        return _check(False, f"asset cannot be read: {exc}", path=str(resolved))
    return _check(
        actual == expected_sha256,
        "asset SHA-256 does not match the author contract",
        path=str(resolved),
        size_bytes=resolved.stat().st_size,
        sha256=actual,
    )


def _hubert_contract(
    hubert: Path, *, hasher: Callable[[Path], str]
) -> dict[str, Any]:
    resolved = hubert.resolve()
    if not (resolved / "config.json").is_file() or not (
        resolved / "preprocessor_config.json"
    ).is_file():
        return _check(
            False,
            "HuBERT directory must contain config.json and preprocessor_config.json",
            path=str(resolved),
        )
    candidates = list(resolved.glob("*.safetensors")) + list(
        resolved.glob("pytorch_model*.bin")
    )
    if len(candidates) != 1:
        return _check(
            False,
            "HuBERT directory must contain exactly one packaged weights file",
            path=str(resolved),
        )
    result = _file_contract(candidates[0], HUBERT_WEIGHTS_SHA256, hasher=hasher)
    result["directory"] = str(resolved)
    return result


def _runner_check(
    weights_path: Path,
    hubert_path: Path,
    checkpoints_path: Path,
    *,
    runner_loader=create_lstmsync_runner,
) -> dict[str, Any]:
    try:
        with redirect_stdout(sys.stderr):
            runner_loader(weights_path, hubert_path, checkpoints_path)
        return _check(True)
    except Exception as exc:
        return _check(False, f"LstmSync runner initialization failed: {exc}")


def evaluate_preflight(
    runtime: dict[str, Any],
    *,
    hubert_path: Path,
    checkpoints_path: Path,
    output_dir: Path,
    runner_loader=create_lstmsync_runner,
    hasher: Callable[[Path], str] = sha256_file,
) -> dict[str, Any]:
    gpu = runtime.get("gpu", {})
    gpu_name = str(gpu.get("name", ""))
    memory_bytes = int(gpu.get("memory_bytes", 0) or 0)
    providers = runtime.get("onnx_runtime", {}).get("providers", [])
    unavailable = [name for name, item in runtime.items() if not item.get("available", False)]
    weights = Path(runtime.get("weights", {}).get("path", "")).resolve()
    hubert = Path(hubert_path).resolve()
    checkpoints = Path(checkpoints_path).resolve()
    output = Path(output_dir).resolve()
    writable, writable_reason = _writable_directory(output)
    checks = {
        "runtime_strict": _check(
            not unavailable,
            "strict runtime probe has unavailable capabilities",
            unavailable=unavailable,
        ),
        "gpu_identity": _check(
            bool(gpu.get("available")) and "RTX 5090" in gpu_name.upper(),
            "GPU 0 is not an RTX 5090",
            name=gpu_name,
        ),
        "gpu_memory_32gb_class": _check(
            memory_bytes >= MIN_32GB_CLASS_BYTES,
            "GPU memory is below the 32 GB class threshold (30 GiB reported minimum)",
            memory_bytes=memory_bytes,
        ),
        "cuda_execution_provider": _check(
            "CUDAExecutionProvider" in providers,
            "ONNX Runtime CUDAExecutionProvider is unavailable",
            providers=providers,
        ),
        "weights_filename": _check(
            weights.name == AUTHOR_WEIGHTS_FILENAME,
            f"weights filename must be exactly {AUTHOR_WEIGHTS_FILENAME}",
            path=str(weights),
        ),
        "hubert_model": _hubert_contract(hubert, hasher=hasher),
        "repair_mask": _file_contract(
            checkpoints / "repair.npy", REPAIR_SHA256, hasher=hasher
        ),
        "insightface_detection": _file_contract(
            checkpoints / "auxiliary/models/buffalo_l/det_10g.onnx",
            DETECTION_SHA256,
            hasher=hasher,
        ),
        "insightface_landmark_2d106": _file_contract(
            checkpoints / "auxiliary/models/buffalo_l/2d106det.onnx",
            LANDMARK_2D106_SHA256,
            hasher=hasher,
        ),
        "lstmsync_runner": _runner_check(
            weights, hubert, checkpoints, runner_loader=runner_loader
        ),
        "output_writable": _check(writable, writable_reason, path=str(output)),
    }
    return {
        "schema_version": "1.0",
        "ok": all(item["ok"] for item in checks.values()),
        "checks": checks,
        "runtime": runtime,
    }


def _configured_path(value: Path | None, env_name: str) -> Path | None:
    if value is not None:
        return value
    configured = os.environ.get(env_name)
    return Path(configured) if configured else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--hubert-model", type=Path)
    parser.add_argument("--checkpoints", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    weights = _configured_path(args.weights, "LSTMSYNC_WEIGHTS")
    hubert = _configured_path(args.hubert_model, "HUBERT_MODEL_PATH")
    checkpoints = _configured_path(args.checkpoints, "AUTHOR_CHECKPOINTS_PATH")
    output = _configured_path(args.output_dir, "GPU_OUTPUT_DIR")
    missing = [
        option
        for option, value in (
            ("--weights/LSTMSYNC_WEIGHTS", weights),
            ("--hubert-model/HUBERT_MODEL_PATH", hubert),
            ("--checkpoints/AUTHOR_CHECKPOINTS_PATH", checkpoints),
            ("--output-dir/GPU_OUTPUT_DIR", output),
        )
        if value is None
    ]
    if missing:
        report = {
            "schema_version": "1.0",
            "ok": False,
            "error": "missing required path configuration: " + ", ".join(missing),
        }
    else:
        assert weights is not None
        assert hubert is not None
        assert checkpoints is not None
        assert output is not None
        try:
            report = evaluate_preflight(
                collect_probe(weights_path=weights),
                hubert_path=hubert,
                checkpoints_path=checkpoints,
                output_dir=output,
            )
        except Exception as exc:
            report = {
                "schema_version": "1.0",
                "ok": False,
                "error": f"runtime probe failed: {type(exc).__name__}: {exc}",
            }
    print(
        json.dumps(report, ensure_ascii=False, indent=2)
        if args.json
        else (
            "preflight: passed"
            if report["ok"]
            else f"preflight: failed ({report.get('error', 'see checks')})"
        )
    )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
