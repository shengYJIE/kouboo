import json
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from gpu_worker.worker.capabilities.lipsync.lstmsync_adapter import (
    LstmSyncRequest,
    create_lstmsync_runner,
    run_lstmsync,
    validate_request,
)


def request(tmp_path, **overrides):
    video = tmp_path / "video.mp4"
    audio = tmp_path / "audio.wav"
    video.write_bytes(b"video")
    audio.write_bytes(b"audio")
    values = dict(
        video_path=video,
        audio_path=audio,
        output_path=tmp_path / "out.mp4",
        video_fps=25,
        audio_sample_rate=16_000,
        audio_channels=1,
    )
    values.update(overrides)
    return LstmSyncRequest(**values)


def author_runtime(tmp_path):
    weights = tmp_path / "256.m.onnx"
    weights.write_bytes(b"onnx")
    hubert = tmp_path / "chinese-hubert-large"
    hubert.mkdir()
    (hubert / "config.json").write_text(
        json.dumps({"hidden_size": 1024}), encoding="utf-8"
    )
    (hubert / "preprocessor_config.json").write_text("{}", encoding="utf-8")
    (hubert / "pytorch_model.bin").write_bytes(b"hubert")
    checkpoints = tmp_path / "checkpoints"
    buffalo = checkpoints / "auxiliary/models/buffalo_l"
    buffalo.mkdir(parents=True)
    (checkpoints / "repair.npy").write_bytes(b"repair")
    (buffalo / "det_10g.onnx").write_bytes(b"detection")
    (buffalo / "2d106det.onnx").write_bytes(b"landmark")
    return weights, hubert, checkpoints


def test_valid_contract_returns_resolved_paths(tmp_path):
    result = validate_request(request(tmp_path))
    assert result["video_fps"] == 25
    assert result["audio_sample_rate"] == 16_000
    assert Path(result["output_path"]).is_absolute()


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"video_fps": 24}, "25fps"),
        ({"audio_sample_rate": 44_100}, "16000Hz"),
        ({"audio_channels": 2}, "mono"),
    ],
)
def test_rejects_incompatible_media_contract(tmp_path, override, message):
    with pytest.raises(ValueError, match=message):
        validate_request(request(tmp_path, **override))


def test_create_runner_uses_only_six_author_constructor_arguments(tmp_path):
    weights, hubert, checkpoints = author_runtime(tmp_path)
    captured = {}

    def factory(**kwargs):
        captured.update(kwargs)
        return "runner"

    assert (
        create_lstmsync_runner(
            weights, hubert, checkpoints, runner_factory=factory
        )
        == "runner"
    )
    assert captured == {
        "human_path": str(weights.resolve()),
        "hubert_path": str(hubert.resolve()),
        "batch_size": 4,
        "sync_offset": 0,
        "scale_h": 1.6,
        "scale_w": 3.6,
    }


def test_create_runner_rejects_non_author_weights_filename(tmp_path):
    weights, hubert, checkpoints = author_runtime(tmp_path)
    wrong = weights.with_name("256m.onnx")
    weights.rename(wrong)

    with pytest.raises(ValueError, match="256.m.onnx"):
        create_lstmsync_runner(
            wrong, hubert, checkpoints, runner_factory=lambda **_kwargs: "runner"
        )


def test_create_runner_requires_author_checkpoint_assets(tmp_path):
    weights, hubert, checkpoints = author_runtime(tmp_path)
    (checkpoints / "repair.npy").unlink()

    with pytest.raises(FileNotFoundError, match="repair.npy"):
        create_lstmsync_runner(
            weights, hubert, checkpoints, runner_factory=lambda **_kwargs: "runner"
        )


def test_create_runner_requires_complete_hubert_directory(tmp_path):
    weights, hubert, checkpoints = author_runtime(tmp_path)
    (hubert / "preprocessor_config.json").unlink()

    with pytest.raises(FileNotFoundError, match="preprocessor_config.json"):
        create_lstmsync_runner(
            weights, hubert, checkpoints, runner_factory=lambda **_kwargs: "runner"
        )


def test_create_runner_reports_non_object_hubert_config(tmp_path):
    weights, hubert, checkpoints = author_runtime(tmp_path)
    (hubert / "config.json").write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="hidden_size"):
        create_lstmsync_runner(
            weights, hubert, checkpoints, runner_factory=lambda **_kwargs: "runner"
        )


def test_run_returns_structured_result_via_injected_runner(tmp_path):
    weights, hubert, checkpoints = author_runtime(tmp_path)

    class Runner:
        def run(self, *_args):
            output = Path(_args[-1])
            output.write_bytes(b"video")
            return output

    result = run_lstmsync(
        request(tmp_path),
        weights,
        hubert,
        checkpoints,
        runner_factory=lambda **_kwargs: Runner(),
    )
    assert result == {
        "status": "completed",
        "output_path": str((tmp_path / "out.mp4").resolve()),
    }


def test_run_rejects_runner_that_did_not_create_output(tmp_path):
    weights, hubert, checkpoints = author_runtime(tmp_path)

    class Runner:
        def run(self, *_args):
            return _args[-1]

    with pytest.raises(FileNotFoundError, match="did not create output"):
        run_lstmsync(
            request(tmp_path),
            weights,
            hubert,
            checkpoints,
            runner_factory=lambda **_kwargs: Runner(),
        )


def _isolated_model_loader():
    source = Path("moxing/lstmsync_func_onnx.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    original_class = next(
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LstmSync"
    )
    loader = next(
        node
        for node in original_class.body
        if isinstance(node, ast.FunctionDef) and node.name == "_load_inference_models"
    )
    isolated_class = ast.ClassDef(
        name="LstmSync",
        bases=[],
        keywords=[],
        body=[loader],
        decorator_list=[],
    )
    module = ast.fix_missing_locations(ast.Module(body=[isolated_class], type_ignores=[]))
    namespace = {}
    exec(compile(module, "<model-loader>", "exec"), namespace)
    return namespace


def test_inference_models_load_once_and_retry_atomically():
    namespace = _isolated_model_loader()
    calls = {"onnx": 0, "extractor": 0, "hubert": 0}

    class Session:
        def __init__(self, *_args, **_kwargs):
            calls["onnx"] += 1

        def get_inputs(self):
            return [SimpleNamespace(name=f"input-{index}") for index in range(4)]

    class Hubert:
        def to(self, _device):
            return self

        def half(self):
            return self

        def eval(self):
            return self

    namespace["ort"] = SimpleNamespace(InferenceSession=Session)
    namespace["Wav2Vec2FeatureExtractor"] = SimpleNamespace(
        from_pretrained=lambda _path: calls.__setitem__(
            "extractor", calls["extractor"] + 1
        ) or object()
    )
    namespace["HubertModel"] = SimpleNamespace(
        from_pretrained=lambda _path: calls.__setitem__(
            "hubert", calls["hubert"] + 1
        ) or Hubert()
    )
    runner = namespace["LstmSync"]()
    runner.human_path = "256.m.onnx"
    runner.hubert_path = "hubert"
    runner.device = "cuda"
    runner._ort_session = None
    runner._input_names = None
    runner._feature_extractor = None
    runner._hubert_model = None

    runner._load_inference_models()
    runner._load_inference_models()

    assert calls == {"onnx": 1, "extractor": 1, "hubert": 1}

    attempts = 0

    def failing_once(_path):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("injected load failure")
        return Hubert()

    namespace["HubertModel"].from_pretrained = failing_once
    retry = namespace["LstmSync"]()
    retry.human_path = "256.m.onnx"
    retry.hubert_path = "hubert"
    retry.device = "cuda"
    retry._ort_session = None
    retry._input_names = None
    retry._feature_extractor = None
    retry._hubert_model = None

    with pytest.raises(RuntimeError, match="injected load failure"):
        retry._load_inference_models()
    assert retry._ort_session is None
    assert retry._feature_extractor is None
    assert retry._hubert_model is None

    retry._load_inference_models()
    assert attempts == 2


def test_final_mux_disables_interactive_stdin():
    source = Path("moxing/lstmsync_func_onnx.py").read_text(encoding="utf-8")
    final_mux = source[source.index("        out.release()") :]
    assert "ffmpeg -nostdin -y" in final_mux
