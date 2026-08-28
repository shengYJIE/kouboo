import hashlib
import json
import sys

from gpu_worker.worker.probes import runtime_probe


def test_sha256_file_reads_in_bounded_chunks(tmp_path, monkeypatch):
    weight = tmp_path / "model.onnx"
    weight.write_bytes(b"0123456789" * 100)
    expected = hashlib.sha256(weight.read_bytes()).hexdigest()
    reads = []
    real_open = runtime_probe.Path.open

    class RecordingReader:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stream.close()

        def read(self, size=-1):
            reads.append(size)
            return self.stream.read(size)

    def recording_open(path, mode="r", *args, **kwargs):
        assert "b" in mode
        return RecordingReader(real_open(path, mode, *args, **kwargs))

    monkeypatch.setattr(runtime_probe.Path, "open", recording_open)

    assert runtime_probe.sha256_file(weight, chunk_size=64) == expected
    assert reads and -1 not in reads and max(reads) == 64


def test_collect_probe_structures_missing_optional_dependencies(tmp_path):
    def missing_import(name):
        raise ModuleNotFoundError(name)

    report = runtime_probe.collect_probe(
        weights_path=tmp_path / "missing.onnx",
        import_module=missing_import,
        which=lambda _name: None,
    )

    assert report["python"]["version"] == sys.version.split()[0]
    assert report["platform"]["available"] is True
    for key in ("ffmpeg", "ffprobe", "pytorch", "cuda", "onnx_runtime", "gpu", "weights"):
        assert report[key]["available"] is False
        assert report[key]["reason"]


def test_command_probe_reports_failed_executable_without_crashing(tmp_path):
    class Failed:
        returncode = 2
        stdout = ""
        stderr = ""

    report = runtime_probe.collect_probe(
        weights_path=tmp_path / "missing.onnx",
        import_module=lambda name: (_ for _ in ()).throw(ModuleNotFoundError(name)),
        which=lambda name: name,
        run=lambda *_args, **_kwargs: Failed(),
    )
    for key in ("ffmpeg", "ffprobe"):
        assert report[key]["available"] is False
        assert report[key]["reason"]


def test_strict_exit_code_and_json_output(monkeypatch, capsys):
    report = {"python": {"available": False, "reason": "requires Python 3.11"}}
    monkeypatch.setattr(runtime_probe, "collect_probe", lambda **_kwargs: report)

    assert runtime_probe.main(["--json"]) == 0
    assert json.loads(capsys.readouterr().out) == report
    assert runtime_probe.main(["--json", "--strict"]) != 0
    assert json.loads(capsys.readouterr().out) == report
