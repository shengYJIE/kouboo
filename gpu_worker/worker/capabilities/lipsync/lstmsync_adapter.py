"""Validation boundary around the licensed author LstmSync runtime."""

from __future__ import annotations

import importlib
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

AUTHOR_WEIGHTS_FILENAME = "256.m.onnx"
REQUIRED_CHECKPOINT_FILES = (
    Path("repair.npy"),
    Path("auxiliary/models/buffalo_l/det_10g.onnx"),
    Path("auxiliary/models/buffalo_l/2d106det.onnx"),
)


@dataclass(frozen=True)
class LstmSyncRequest:
    video_path: Path
    audio_path: Path
    output_path: Path
    video_fps: int
    audio_sample_rate: int
    audio_channels: int


def validate_request(request: LstmSyncRequest) -> dict[str, Any]:
    video = Path(request.video_path).resolve()
    audio = Path(request.audio_path).resolve()
    output = Path(request.output_path).resolve()
    for label, path in (("video", video), ("audio", audio)):
        if not path.is_file():
            raise FileNotFoundError(f"{label} path does not exist: {path}")
    if request.video_fps != 25:
        raise ValueError("video must be 25fps")
    if request.audio_sample_rate != 16_000:
        raise ValueError("audio must be 16000Hz")
    if request.audio_channels != 1:
        raise ValueError("audio must be mono")
    if not output.parent.is_dir() or not os.access(output.parent, os.W_OK):
        raise ValueError(f"output parent is not writable: {output.parent}")
    return {
        "video_path": str(video),
        "audio_path": str(audio),
        "output_path": str(output),
        "video_fps": request.video_fps,
        "audio_sample_rate": request.audio_sample_rate,
        "audio_channels": request.audio_channels,
    }


def validate_author_runtime_paths(
    human_model_path: Path,
    hubert_model_path: Path,
    checkpoints_path: Path,
) -> tuple[Path, Path, Path]:
    human = Path(human_model_path).resolve()
    hubert = Path(hubert_model_path).resolve()
    checkpoints = Path(checkpoints_path).resolve()
    if human.name != AUTHOR_WEIGHTS_FILENAME:
        raise ValueError(
            f"LstmSync weights filename must be exactly {AUTHOR_WEIGHTS_FILENAME}"
        )
    if not human.is_file():
        raise FileNotFoundError(f"human model path does not exist: {human}")
    if not hubert.is_dir():
        raise FileNotFoundError(f"HuBERT model directory does not exist: {hubert}")
    for relative in (Path("config.json"), Path("preprocessor_config.json")):
        candidate = hubert / relative
        if not candidate.is_file():
            raise FileNotFoundError(f"HuBERT asset does not exist: {candidate}")
    weights = list(hubert.glob("*.safetensors")) + list(hubert.glob("pytorch_model*.bin"))
    if not weights:
        raise FileNotFoundError(f"HuBERT weights do not exist in: {hubert}")
    try:
        config = json.loads((hubert / "config.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"HuBERT config.json is malformed: {exc}") from exc
    hidden_size = config.get("hidden_size") if isinstance(config, dict) else None
    if type(hidden_size) is not int or hidden_size != 1024:
        raise ValueError(f"HuBERT hidden_size must be 1024, got {hidden_size!r}")
    if checkpoints.name != "checkpoints":
        raise ValueError("author checkpoints directory must be named checkpoints")
    for relative in REQUIRED_CHECKPOINT_FILES:
        candidate = checkpoints / relative
        if not candidate.is_file():
            raise FileNotFoundError(f"author checkpoint asset does not exist: {candidate}")
    return human, hubert, checkpoints


@contextmanager
def _author_working_directory(checkpoints: Path) -> Iterator[None]:
    previous = Path.cwd()
    os.chdir(checkpoints.parent)
    try:
        yield
    finally:
        os.chdir(previous)


def create_lstmsync_runner(
    human_model_path: Path,
    hubert_model_path: Path,
    checkpoints_path: Path = Path("checkpoints"),
    *,
    batch_size: int = 4,
    sync_offset: int = 0,
    scale_h: float = 1.6,
    scale_w: float = 3.6,
    runner_factory: Callable[..., Any] | None = None,
) -> Any:
    human, hubert, checkpoints = validate_author_runtime_paths(
        human_model_path, hubert_model_path, checkpoints_path
    )
    factory = runner_factory or importlib.import_module(
        "moxing.lstmsync_func_onnx"
    ).LstmSync
    with _author_working_directory(checkpoints):
        return factory(
            human_path=str(human),
            hubert_path=str(hubert),
            batch_size=batch_size,
            sync_offset=sync_offset,
            scale_h=scale_h,
            scale_w=scale_w,
        )


def run_lstmsync(
    request: LstmSyncRequest,
    human_model_path: Path,
    hubert_model_path: Path,
    checkpoints_path: Path = Path("checkpoints"),
    *,
    runner_factory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    contract = validate_request(request)
    runner = create_lstmsync_runner(
        human_model_path,
        hubert_model_path,
        checkpoints_path,
        runner_factory=runner_factory,
    )
    output = Path(contract["output_path"])
    stem = output.with_suffix("")
    produced = runner.run(
        contract["video_path"],
        str(stem) + "-25fps.mp4",
        str(stem) + "-silent",
        contract["audio_path"],
        str(stem) + "-16k.wav",
        contract["output_path"],
    )
    produced_path = Path(produced).resolve() if produced else output
    if not produced_path.is_file():
        raise FileNotFoundError(f"LstmSync runner did not create output: {produced_path}")
    return {"status": "completed", "output_path": str(produced_path)}
