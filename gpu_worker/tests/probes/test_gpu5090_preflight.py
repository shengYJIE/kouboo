import json
from pathlib import Path

from gpu_worker.worker.probes import gpu5090_preflight


def author_paths(tmp_path):
    weights = tmp_path / "256.m.onnx"
    weights.write_bytes(b"weights")
    hubert = tmp_path / "chinese-hubert-large"
    hubert.mkdir()
    (hubert / "config.json").write_text("{}", encoding="utf-8")
    (hubert / "preprocessor_config.json").write_text("{}", encoding="utf-8")
    (hubert / "pytorch_model.bin").write_bytes(b"hubert")
    checkpoints = tmp_path / "checkpoints"
    buffalo = checkpoints / "auxiliary/models/buffalo_l"
    buffalo.mkdir(parents=True)
    (checkpoints / "repair.npy").write_bytes(b"repair")
    (buffalo / "det_10g.onnx").write_bytes(b"detection")
    (buffalo / "2d106det.onnx").write_bytes(b"landmark")
    output = tmp_path / "output"
    output.mkdir()
    return weights, hubert, checkpoints, output


def complete_runtime(weights):
    available = {"available": True}
    return {
        "python": available,
        "platform": available,
        "ffmpeg": available,
        "ffprobe": available,
        "pytorch": available,
        "cuda": available,
        "gpu": {
            "available": True,
            "name": "NVIDIA GeForce RTX 5090",
            "memory_bytes": 32 * 1024**3,
        },
        "onnx_runtime": {
            "available": True,
            "providers": ["CUDAExecutionProvider"],
        },
        "weights": {"available": True, "path": str(weights.resolve())},
    }


def author_hash(path: Path):
    expected = {
        "repair.npy": gpu5090_preflight.REPAIR_SHA256,
        "det_10g.onnx": gpu5090_preflight.DETECTION_SHA256,
        "2d106det.onnx": gpu5090_preflight.LANDMARK_2D106_SHA256,
        "pytorch_model.bin": gpu5090_preflight.HUBERT_WEIGHTS_SHA256,
    }
    return expected[path.name]


def test_preflight_validates_author_assets_and_initializes_runner(tmp_path):
    weights, hubert, checkpoints, output = author_paths(tmp_path)
    calls = []

    report = gpu5090_preflight.evaluate_preflight(
        complete_runtime(weights),
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        output_dir=output,
        runner_loader=lambda *paths: calls.append(paths) or object(),
        hasher=author_hash,
    )

    assert report["ok"] is True
    assert calls == [(weights.resolve(), hubert.resolve(), checkpoints.resolve())]
    assert report["checks"]["weights_filename"]["ok"] is True
    assert report["checks"]["repair_mask"]["ok"] is True
    assert report["checks"]["insightface_detection"]["ok"] is True
    assert report["checks"]["insightface_landmark_2d106"]["ok"] is True


def test_preflight_rejects_non_author_filename_and_missing_asset(tmp_path):
    weights, hubert, checkpoints, output = author_paths(tmp_path)
    wrong = weights.with_name("256m.onnx")
    weights.rename(wrong)
    (checkpoints / "repair.npy").unlink()

    report = gpu5090_preflight.evaluate_preflight(
        complete_runtime(wrong),
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        output_dir=output,
        runner_loader=lambda *_paths: object(),
        hasher=author_hash,
    )

    assert report["ok"] is False
    assert report["checks"]["weights_filename"]["ok"] is False
    assert report["checks"]["repair_mask"]["ok"] is False


def test_preflight_rejects_hubert_weights_hash_mismatch(tmp_path):
    weights, hubert, checkpoints, output = author_paths(tmp_path)

    report = gpu5090_preflight.evaluate_preflight(
        complete_runtime(weights),
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        output_dir=output,
        runner_loader=lambda *_paths: object(),
        hasher=lambda path: "wrong" if path.name == "pytorch_model.bin" else author_hash(path),
    )

    assert report["checks"]["hubert_model"]["ok"] is False


def test_preflight_rejects_non_5090_gpu(tmp_path):
    weights, hubert, checkpoints, output = author_paths(tmp_path)
    runtime = complete_runtime(weights)
    runtime["gpu"]["name"] = "NVIDIA GeForce RTX 4090"

    report = gpu5090_preflight.evaluate_preflight(
        runtime,
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        output_dir=output,
        runner_loader=lambda *_paths: object(),
        hasher=author_hash,
    )

    assert report["ok"] is False
    assert report["checks"]["gpu_identity"]["ok"] is False


def test_preflight_rejects_missing_cuda_execution_provider(tmp_path):
    weights, hubert, checkpoints, output = author_paths(tmp_path)
    runtime = complete_runtime(weights)
    runtime["onnx_runtime"] = {
        "available": False,
        "providers": ["CPUExecutionProvider"],
    }

    report = gpu5090_preflight.evaluate_preflight(
        runtime,
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        output_dir=output,
        runner_loader=lambda *_paths: object(),
        hasher=author_hash,
    )

    assert report["ok"] is False
    assert report["checks"]["cuda_execution_provider"]["ok"] is False


def test_preflight_reports_runner_initialization_failure(tmp_path):
    weights, hubert, checkpoints, output = author_paths(tmp_path)

    def reject_runner(*_paths):
        raise RuntimeError("runner rejected author assets")

    report = gpu5090_preflight.evaluate_preflight(
        complete_runtime(weights),
        hubert_path=hubert,
        checkpoints_path=checkpoints,
        output_dir=output,
        runner_loader=reject_runner,
        hasher=author_hash,
    )

    assert report["ok"] is False
    assert report["checks"]["lstmsync_runner"] == {
        "ok": False,
        "reason": (
            "LstmSync runner initialization failed: "
            "runner rejected author assets"
        ),
    }


def test_cli_requires_author_checkpoints_configuration(monkeypatch, capsys):
    for name in (
        "LSTMSYNC_WEIGHTS",
        "HUBERT_MODEL_PATH",
        "AUTHOR_CHECKPOINTS_PATH",
        "GPU_OUTPUT_DIR",
    ):
        monkeypatch.delenv(name, raising=False)

    assert gpu5090_preflight.main(["--json"]) == 1
    assert "AUTHOR_CHECKPOINTS_PATH" in capsys.readouterr().out


def test_cli_passes_explicit_paths_to_preflight(tmp_path, monkeypatch):
    weights, hubert, checkpoints, output = author_paths(tmp_path)
    captured = {}
    monkeypatch.setattr(
        gpu5090_preflight,
        "collect_probe",
        lambda *, weights_path: complete_runtime(weights_path),
    )

    def evaluate(runtime, **kwargs):
        captured.update(kwargs)
        return {"schema_version": "1.0", "ok": True, "checks": {}, "runtime": runtime}

    monkeypatch.setattr(gpu5090_preflight, "evaluate_preflight", evaluate)
    assert (
        gpu5090_preflight.main(
            [
                "--json",
                "--weights",
                str(weights),
                "--hubert-model",
                str(hubert),
                "--checkpoints",
                str(checkpoints),
                "--output-dir",
                str(output),
            ]
        )
        == 0
    )
    assert captured["checkpoints_path"] == checkpoints


def test_cli_serializes_probe_exception_as_json(tmp_path, monkeypatch, capsys):
    weights, hubert, checkpoints, output = author_paths(tmp_path)

    def reject_probe(**_kwargs):
        raise RuntimeError("probe exploded")

    monkeypatch.setattr(gpu5090_preflight, "collect_probe", reject_probe)
    code = gpu5090_preflight.main(
        [
            "--json",
            "--weights",
            str(weights),
            "--hubert-model",
            str(hubert),
            "--checkpoints",
            str(checkpoints),
            "--output-dir",
            str(output),
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload == {
        "schema_version": "1.0",
        "ok": False,
        "error": "runtime probe failed: RuntimeError: probe exploded",
    }


def test_cli_keeps_runner_loader_chatter_out_of_json_stdout(
    tmp_path, monkeypatch, capsys
):
    weights, hubert, checkpoints, output = author_paths(tmp_path)
    monkeypatch.setattr(
        gpu5090_preflight,
        "collect_probe",
        lambda *, weights_path: complete_runtime(weights_path),
    )

    def chatter_loader(*_paths):
        print("Applied providers: CUDAExecutionProvider")
        return object()

    def evaluate(runtime, *, hubert_path, checkpoints_path, output_dir):
        runner = gpu5090_preflight._runner_check(
            Path(runtime["weights"]["path"]),
            hubert_path,
            checkpoints_path,
            runner_loader=chatter_loader,
        )
        return {
            "schema_version": "1.0",
            "ok": runner["ok"],
            "checks": {"lstmsync_runner": runner},
            "runtime": runtime,
        }

    monkeypatch.setattr(gpu5090_preflight, "evaluate_preflight", evaluate)
    code = gpu5090_preflight.main(
        [
            "--json",
            "--weights",
            str(weights),
            "--hubert-model",
            str(hubert),
            "--checkpoints",
            str(checkpoints),
            "--output-dir",
            str(output),
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert code == 0
    assert payload["ok"] is True
    assert "Applied providers: CUDAExecutionProvider" in captured.err
