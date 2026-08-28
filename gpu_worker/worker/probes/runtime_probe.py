"""Runtime capability probe that remains usable without GPU dependencies."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

DEFAULT_WEIGHTS_PATH = Path(os.environ.get("LSTMSYNC_WEIGHTS", "moxing/256.m.onnx"))
REQUIRED_PYTHON = (3, 11)


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _missing(reason: str, **details: Any) -> dict[str, Any]:
    return {"available": False, "reason": reason, **details}


def _command_probe(name: str, which: Callable[[str], str | None], run: Callable[..., Any]) -> dict[str, Any]:
    executable = which(name)
    if not executable:
        return _missing(f"{name} executable not found")
    try:
        completed = run([executable, "-version"], capture_output=True, text=True, timeout=5, check=False)
        lines = (completed.stdout or completed.stderr).splitlines()
        if completed.returncode != 0:
            return _missing(f"{name} returned exit code {completed.returncode}", path=executable)
        return {"available": True, "path": executable, "version": lines[0] if lines else "unknown"}
    except (OSError, subprocess.SubprocessError) as exc:
        return _missing(f"{name} probe failed: {exc}", path=executable)


def collect_probe(
    weights_path: str | Path = DEFAULT_WEIGHTS_PATH,
    *,
    import_module: Callable[[str], Any] = importlib.import_module,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., Any] = subprocess.run,
) -> dict[str, Any]:
    version = sys.version_info[:2]
    python_ok = version == REQUIRED_PYTHON
    report: dict[str, Any] = {
        "python": {
            "available": python_ok,
            "version": sys.version.split()[0],
            **({} if python_ok else {"reason": "requires Python 3.11"}),
        },
        "platform": {"available": True, "system": platform.system(), "release": platform.release(), "machine": platform.machine()},
        "ffmpeg": _command_probe("ffmpeg", which, run),
        "ffprobe": _command_probe("ffprobe", which, run),
    }

    try:
        torch = import_module("torch")
        report["pytorch"] = {"available": True, "version": str(torch.__version__)}
        cuda_available = bool(torch.cuda.is_available())
        report["cuda"] = (
            {"available": True, "version": getattr(torch.version, "cuda", None), "bf16_supported": bool(torch.cuda.is_bf16_supported())}
            if cuda_available
            else _missing("PyTorch reports CUDA unavailable")
        )
        if cuda_available:
            props = torch.cuda.get_device_properties(0)
            report["gpu"] = {"available": True, "name": torch.cuda.get_device_name(0), "memory_bytes": int(props.total_memory)}
        else:
            report["gpu"] = _missing("no CUDA GPU detected")
    except (ImportError, OSError, RuntimeError, AttributeError) as exc:
        report["pytorch"] = _missing(f"PyTorch unavailable: {exc}")
        report["cuda"] = _missing("CUDA cannot be probed without working PyTorch")
        report["gpu"] = _missing("GPU cannot be probed without working PyTorch CUDA")

    try:
        ort = import_module("onnxruntime")
        providers = list(ort.get_available_providers())
        cuda_provider = "CUDAExecutionProvider" in providers
        report["onnx_runtime"] = {
            "available": cuda_provider,
            "version": str(ort.__version__),
            "providers": providers,
            **({} if cuda_provider else {"reason": "CUDAExecutionProvider unavailable"}),
        }
    except (ImportError, OSError, RuntimeError, AttributeError) as exc:
        report["onnx_runtime"] = _missing(f"ONNX Runtime unavailable: {exc}", providers=[])

    weight = Path(weights_path)
    if weight.is_file():
        report["weights"] = {"available": True, "path": str(weight.resolve()), "size_bytes": weight.stat().st_size, "sha256": sha256_file(weight)}
    else:
        report["weights"] = _missing("LstmSync ONNX weights not found", path=str(weight.resolve()))
    return report


def _diagnostic_text(report: dict[str, Any]) -> str:
    return "\n".join(f"{name}: {'available' if item['available'] else 'unavailable'}" + (f" ({item.get('reason')})" if item.get("reason") else "") for name, item in report.items())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--strict", action="store_true", help="fail if a required capability is unavailable")
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS_PATH)
    args = parser.parse_args(argv)
    report = collect_probe(weights_path=args.weights)
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else _diagnostic_text(report))
    return 1 if args.strict and any(not item["available"] for item in report.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
