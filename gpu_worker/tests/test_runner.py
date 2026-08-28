"""GPU Worker runtime entrypoint and configuration contracts"""
import ast
import http.client
import json
import logging
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


def test_http_client_loggers_do_not_emit_presigned_urls():
    from worker import runner  # noqa: F401

    assert logging.getLogger("httpx").level >= logging.WARNING
    assert logging.getLogger("httpcore").level >= logging.WARNING


@pytest.fixture
def base_env(monkeypatch):
    """Minimal valid environment for WorkerConfig"""
    monkeypatch.setenv("KOUBOO_API_URL", "http://backend:8000")
    monkeypatch.setenv("WORKER_TOKEN", "test-token")
    monkeypatch.setenv("S3_ENDPOINT", "http://s3")
    monkeypatch.setenv("S3_ACCESS_KEY", "key")
    monkeypatch.setenv("S3_SECRET_KEY", "secret")
    monkeypatch.setenv("S3_BUCKET", "bucket")
    return monkeypatch


class TestWorkerConfig:
    """WorkerConfig.from_env() must read Compose-provided environment"""

    def test_from_env_reads_kouboo_api_url(self, base_env):
        """KOUBOO_API_URL is the canonical API base URL"""
        from worker.config import WorkerConfig

        config = WorkerConfig.from_env()
        assert config.api_base_url == "http://backend:8000"

    @pytest.mark.parametrize(
        "legacy_name",
        ["KOUBOU_WORKER_API_URL", "KOUBOU_API_URL"],
    )
    def test_from_env_keeps_legacy_api_urls_compatible(self, base_env, legacy_name):
        base_env.delenv("KOUBOO_API_URL")
        base_env.setenv(legacy_name, "https://legacy-worker.example")
        from worker.config import WorkerConfig

        config = WorkerConfig.from_env()
        assert config.api_base_url == "https://legacy-worker.example"

    def test_default_capabilities_cover_the_mobile_workflow(self, base_env):
        from worker.config import WorkerConfig

        config = WorkerConfig.from_env()
        assert config.capabilities == [
            "asr",
            "rewrite",
            "tts",
            "avatar",
            "lipsync",
            "render",
            "video_generation",
        ]

    def test_from_env_reads_max_concurrent_tasks(self, base_env):
        """MAX_CONCURRENT_TASKS is the canonical concurrency name"""
        base_env.setenv("MAX_CONCURRENT_TASKS", "4")
        from worker.config import WorkerConfig

        config = WorkerConfig.from_env()
        assert config.max_concurrency == 4

    def test_from_env_reads_worker_health_port(self, base_env):
        """WORKER_HEALTH_PORT allows an isolated worker health listener"""
        base_env.setenv("WORKER_HEALTH_PORT", "18001")
        from worker.config import WorkerConfig

        config = WorkerConfig.from_env()
        assert config.health_port == 18001

    def test_from_env_reads_lstmsync_batch_size(self, base_env):
        base_env.setenv("LSTMSYNC_BATCH_SIZE", "8")
        from worker.config import WorkerConfig

        config = WorkerConfig.from_env()
        assert config.lstmsync_batch_size == 8

    def test_config_accepts_batch_32(self, base_env):
        base_env.setenv("LSTMSYNC_BATCH_SIZE", "32")
        from worker.config import WorkerConfig

        assert WorkerConfig.from_env().lstmsync_batch_size == 32

    def test_default_heartbeat_interval_is_fifteen_seconds(self, base_env):
        from worker.config import WorkerConfig

        assert WorkerConfig.from_env().heartbeat_interval == 15

    @pytest.mark.parametrize("value", ["4", "101"])
    def test_heartbeat_interval_must_fit_safe_lease_window(self, base_env, value):
        base_env.setenv("HEARTBEAT_INTERVAL", value)
        from worker.config import WorkerConfig

        with pytest.raises(ValueError, match="HEARTBEAT_INTERVAL"):
            WorkerConfig.from_env()

    @pytest.mark.parametrize(
        "missing_var,match_text",
        [
            ("WORKER_TOKEN", "WORKER_TOKEN"),
            ("S3_ENDPOINT", "S3_ENDPOINT"),
            ("S3_BUCKET", "S3_BUCKET"),
            ("S3_ACCESS_KEY", "S3_ACCESS_KEY"),
            ("S3_SECRET_KEY", "S3_SECRET_KEY"),
        ],
    )
    def test_missing_required_var_fails_fast(self, base_env, missing_var, match_text):
        """Missing required environment variable raises ValueError before network/model work"""
        base_env.delenv(missing_var, raising=False)
        from worker.config import WorkerConfig

        with pytest.raises(ValueError, match=match_text):
            WorkerConfig.from_env()

    @pytest.mark.parametrize(
        "invalid_var,invalid_value,match_text",
        [
            ("WORKER_CAPABILITIES", "  ", "WORKER_CAPABILITIES"),
            ("WORKER_CAPABILITIES", " , ", "WORKER_CAPABILITIES"),
            ("WORKER_MODEL_VERSIONS", "[]", "WORKER_MODEL_VERSIONS"),
            ("MAX_CONCURRENT_TASKS", "0", "MAX_CONCURRENT_TASKS"),
            ("AVAILABLE_VRAM_MIB", "-1", "AVAILABLE_VRAM_MIB"),
            ("LSTMSYNC_BATCH_SIZE", "0", "LSTMSYNC_BATCH_SIZE"),
            ("LSTMSYNC_BATCH_SIZE", "33", "LSTMSYNC_BATCH_SIZE"),
        ],
    )
    def test_config_invariants_enforced_at_parse_time(self, base_env, invalid_var, invalid_value, match_text):
        """Config parsing enforces invariants: capabilities non-empty, model_versions dict, concurrency>=1, vram>=0"""
        base_env.setenv(invalid_var, invalid_value)
        from worker.config import WorkerConfig

        with pytest.raises(ValueError, match=match_text):
            WorkerConfig.from_env()


class TestCapabilityValidation:
    """Capabilities and their model paths must be validated before claiming work"""

    def test_capabilities_parsed_from_worker_capabilities(self, base_env):
        """WORKER_CAPABILITIES is comma-separated list"""
        base_env.setenv("WORKER_CAPABILITIES", "lipsync,asr,tts")
        from worker.config import WorkerConfig

        config = WorkerConfig.from_env()
        assert config.capabilities == ["lipsync", "asr", "tts"]

    @pytest.mark.parametrize(
        "missing_path_var",
        ["LSTMSYNC_WEIGHTS", "HUBERT_MODEL", "CHECKPOINTS"],
    )
    def test_lipsync_capability_requires_each_model_path(self, base_env, tmp_path, missing_path_var):
        """lipsync capability requires LSTMSYNC_WEIGHTS, HUBERT_MODEL, CHECKPOINTS independently"""
        base_env.setenv("WORKER_CAPABILITIES", "lipsync")

        weights = tmp_path / "256.m.onnx"
        weights.touch()
        hubert_dir = tmp_path / "hubert"
        hubert_dir.mkdir()
        checkpoints_dir = tmp_path / "checkpoints"
        checkpoints_dir.mkdir()

        base_env.setenv("LSTMSYNC_WEIGHTS", str(weights))
        base_env.setenv("HUBERT_MODEL", str(hubert_dir))
        base_env.setenv("CHECKPOINTS", str(checkpoints_dir))
        base_env.delenv(missing_path_var, raising=False)

        from worker.config import WorkerConfig

        config = WorkerConfig.from_env()
        errors = config.validate_capability_requirements()
        assert any(missing_path_var in err for err in errors)

    def test_validation_passes_when_required_paths_exist(self, base_env, tmp_path):
        """validate_capability_requirements returns empty list when all paths exist"""
        weights = tmp_path / "256.m.onnx"
        weights.touch()
        hubert_dir = tmp_path / "hubert"
        hubert_dir.mkdir()
        checkpoints_dir = tmp_path / "checkpoints"
        checkpoints_dir.mkdir()

        base_env.setenv("WORKER_CAPABILITIES", "lipsync")
        base_env.setenv("LSTMSYNC_WEIGHTS", str(weights))
        base_env.setenv("HUBERT_MODEL", str(hubert_dir))
        base_env.setenv("CHECKPOINTS", str(checkpoints_dir))
        from worker.config import WorkerConfig

        config = WorkerConfig.from_env()
        errors = config.validate_capability_requirements()
        assert errors == []


class TestHealthEndpoint:
    """Health endpoint reports ready state and runs on loopback HTTP"""

    def test_build_health_reports_not_ready_when_capability_missing(self, base_env):
        """build_health returns ready: false when config requires capability but it's not loaded"""
        base_env.setenv("WORKER_CAPABILITIES", "lipsync")
        from worker.config import WorkerConfig
        from worker.health import build_health

        config = WorkerConfig.from_env()
        loaded_capabilities = {}
        health = build_health(config, loaded_capabilities=loaded_capabilities)
        assert health["ready"] is False
        assert "lipsync" in str(health)

    def test_build_health_reports_ready_when_all_capabilities_loaded(self, base_env):
        """build_health returns ready: true when all configured capabilities are loaded"""
        base_env.setenv("WORKER_CAPABILITIES", "lipsync,asr")
        from worker.config import WorkerConfig
        from worker.health import build_health

        config = WorkerConfig.from_env()
        loaded_capabilities = {"lipsync": True, "asr": True}
        health = build_health(config, loaded_capabilities=loaded_capabilities)
        assert health["ready"] is True

    def test_build_health_reports_runtime_state_without_secrets(self, base_env):
        from types import SimpleNamespace

        from worker.config import WorkerConfig
        from worker.health import build_health

        config = WorkerConfig.from_env()
        runtime = SimpleNamespace(
            current_task_id=42,
            current_stage="render",
            current_stage_progress=80,
            free_vram_mib=lambda: 6144,
        )

        health = build_health(
            config,
            loaded_capabilities={name: True for name in config.capabilities},
            runtime_state=runtime,
        )

        assert health["free_vram_mib"] == 6144
        assert health["active_task_id"] == 42
        assert health["stage"] == "render"
        assert health["stage_progress"] == 80
        assert "worker_token" not in health

    def test_health_server_binds_loopback_and_serves_json(self, base_env):
        """HealthServer.start() is synchronous: once it returns, server.port is usable"""
        base_env.setenv("WORKER_CAPABILITIES", "lipsync")
        from worker.config import WorkerConfig
        from worker.health import HealthServer

        config = WorkerConfig.from_env()
        loaded_capabilities = {"lipsync": True}
        server = HealthServer(port=0, config=config, loaded_capabilities=loaded_capabilities)
        server.start()
        try:
            assert server.port is not None, "start() must set server.port before returning"

            conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=2)
            conn.request("GET", "/health")
            response = conn.getresponse()
            body = response.read()
            conn.close()

            assert response.status == 200
            data = json.loads(body)
            assert data["ready"] is True
        finally:
            server.stop()

    def test_health_server_stops_cleanly(self, base_env):
        """Health server can be stopped without hanging"""
        from worker.config import WorkerConfig
        from worker.health import HealthServer

        config = WorkerConfig.from_env()
        loaded_capabilities = {}
        server = HealthServer(port=0, config=config, loaded_capabilities=loaded_capabilities)
        server.start()
        try:
            assert server.port is not None
        finally:
            server.stop()

        assert not server.is_running()


class TestGenerationProgress:
    def _worker(self, tmp_path):
        from types import SimpleNamespace

        from worker.runner import GPUWorker

        return GPUWorker(
            SimpleNamespace(
                api_base_url="http://test",
                worker_token="token",
                workspace=tmp_path / "workspace",
                heartbeat_interval=0,
                lease_duration=300,
            )
        )

    def test_progress_is_monotonic_and_stops_before_completion(self, tmp_path):
        worker = self._worker(tmp_path)
        worker._set_progress(70)
        worker._set_progress(60)
        assert worker.current_progress == 70
        worker._set_progress(100)
        assert worker.current_progress == 99

    def test_stage_is_explicit_and_bounded(self, tmp_path):
        worker = self._worker(tmp_path)
        worker._set_stage("speech", 125)
        assert (worker.current_stage, worker.current_stage_progress) == (
            "speech",
            100,
        )


def test_classify_failure_only_retries_explicit_infrastructure_errors():
    from worker.failures import FailureReport, RetryableTaskError, classify_failure

    retryable = classify_failure(
        RetryableTaskError("OSS_TEMPORARY", "upload timeout")
    )
    permanent = classify_failure(ValueError("avatar_asset_id must be positive"))

    assert retryable == FailureReport("OSS_TEMPORARY", True, "upload timeout")
    assert permanent.retryable is False

    @pytest.mark.asyncio
    async def test_heartbeat_reuses_actual_progress_without_time_increment(
        self, tmp_path, monkeypatch
    ):
        worker = self._worker(tmp_path)
        worker.current_task_id = 42
        worker.current_lease_token = "lease"
        worker.current_progress = 70
        sent = []

        async def heartbeat(progress):
            sent.append(progress)
            if len(sent) == 2:
                worker.cancel_event.set()
                return False
            return True

        monkeypatch.setattr(worker, "_heartbeat_once", heartbeat)
        await worker._heartbeat_loop()
        assert sent == [70, 70]


class TestMainCompatibility:
    """main.py is a thin compatibility module: imports/re-exports only, no implementations"""

    def test_main_exports_b3_runtime_names(self):
        """main.py exports GPUWorker, execute_segmented_lipsync, TaskCancelled, LipsyncCancelled"""
        from main import GPUWorker, TaskCancelled, LipsyncCancelled, execute_segmented_lipsync

        assert GPUWorker is not None
        assert execute_segmented_lipsync is not None
        assert TaskCancelled is not None
        assert LipsyncCancelled is not None

    def test_main_contains_no_class_or_function_definitions(self):
        """main.py may contain imports/re-exports and __main__ block, but no class or function implementations"""
        main_file = Path(__file__).parent.parent / "main.py"
        source = main_file.read_text(encoding="utf-8")
        tree = ast.parse(source)

        class_defs = [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
        func_defs = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]

        assert class_defs == [], f"main.py must not define classes, found: {class_defs}"
        assert func_defs == [], f"main.py must not define functions, found: {func_defs}"


class TestWorkerRunnerModule:
    """worker.runner is the new runtime owner, exposing main and B3 protocol names"""

    def test_worker_runner_is_importable(self):
        """worker.runner module exists and can be imported"""
        import worker.runner

        assert worker.runner is not None

    def test_worker_runner_exposes_main_and_b3_names(self):
        """worker.runner exposes main() and B3 runtime names for compatibility re-exports"""
        from worker.runner import main, GPUWorker, TaskCancelled, LipsyncCancelled, execute_segmented_lipsync

        assert callable(main)
        assert GPUWorker is not None
        assert TaskCancelled is not None
        assert LipsyncCancelled is not None
        assert execute_segmented_lipsync is not None

    def test_cleanup_workspace_releases_cuda_allocator(
        self, monkeypatch, tmp_path
    ):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import worker.runner as runner

        workspace = tmp_path / "task"
        workspace.mkdir()
        empty_cache = Mock()
        monkeypatch.setitem(
            sys.modules,
            "torch",
            SimpleNamespace(
                cuda=SimpleNamespace(
                    is_available=lambda: True,
                    empty_cache=empty_cache,
                )
            ),
        )

        worker = object.__new__(runner.GPUWorker)
        worker._cleanup_workspace(workspace)

        assert not workspace.exists()
        empty_cache.assert_called_once_with()

    @pytest.mark.asyncio
    async def test_loads_every_configured_mobile_capability(
        self, monkeypatch, tmp_path
    ):
        from types import ModuleType, SimpleNamespace

        import worker.runner as runner

        config = SimpleNamespace(
            api_base_url="http://test",
            worker_token="token",
            workspace=tmp_path / "workspace",
            capabilities=[
                "asr",
                "rewrite",
                "tts",
                "avatar",
                "lipsync",
                "render",
                "video_generation",
                "unsupported",
            ],
            lstmsync_weights=tmp_path / "weights.onnx",
            hubert_model=tmp_path / "hubert",
            checkpoints=tmp_path / "checkpoints",
            lstmsync_batch_size=8,
        )
        worker = runner.GPUWorker(config)
        loaded = {}
        calls = {"lipsync": 0, "generation": 0, "batch_size": None}

        def load_lipsync(*_args, **kwargs):
            calls["lipsync"] += 1
            calls["batch_size"] = kwargs.get("batch_size")
            return object()

        def load_generation():
            calls["generation"] += 1

        monkeypatch.setattr(runner, "create_lstmsync_runner", load_lipsync)
        monkeypatch.setattr(worker, "_load_generation_models", load_generation)
        avatar_prepare = ModuleType("worker.capabilities.avatar.prepare")
        avatar_prepare.CV2_AVAILABLE = True
        monkeypatch.setitem(
            sys.modules, "worker.capabilities.avatar.prepare", avatar_prepare
        )
        monkeypatch.setattr(shutil, "which", lambda _binary: "/usr/bin/tool")
        try:
            worker._load_configured_capabilities(loaded)
        finally:
            await worker.client.aclose()

        assert loaded == {
            capability: True
            for capability in config.capabilities
            if capability != "unsupported"
        }
        assert calls == {"lipsync": 1, "generation": 1, "batch_size": 8}

    @pytest.mark.asyncio
    async def test_avatar_is_not_ready_without_opencv(self, monkeypatch, tmp_path):
        from types import ModuleType, SimpleNamespace

        from worker.runner import GPUWorker

        worker = GPUWorker(
            SimpleNamespace(
                api_base_url="http://test",
                worker_token="token",
                workspace=tmp_path / "workspace",
                capabilities=["avatar"],
            )
        )
        avatar_prepare = ModuleType("worker.capabilities.avatar.prepare")
        avatar_prepare.CV2_AVAILABLE = False
        monkeypatch.setitem(
            sys.modules, "worker.capabilities.avatar.prepare", avatar_prepare
        )
        monkeypatch.setattr(shutil, "which", lambda _binary: "/usr/bin/tool")
        try:
            with pytest.raises(RuntimeError, match="OpenCV"):
                worker._load_configured_capabilities({})
        finally:
            await worker.client.aclose()

    @pytest.mark.asyncio
    async def test_render_is_not_ready_without_ffmpeg(self, monkeypatch, tmp_path):
        from types import SimpleNamespace

        from worker.runner import GPUWorker

        worker = GPUWorker(
            SimpleNamespace(
                api_base_url="http://test",
                worker_token="token",
                workspace=tmp_path / "workspace",
                capabilities=["render"],
            )
        )
        monkeypatch.setattr(shutil, "which", lambda _binary: None)
        try:
            with pytest.raises(RuntimeError, match="ffmpeg"):
                worker._load_configured_capabilities({})
        finally:
            await worker.client.aclose()

    @pytest.mark.asyncio
    async def test_render_is_not_ready_when_font_validation_fails(
        self, monkeypatch, tmp_path
    ):
        from types import SimpleNamespace

        import worker.runner as runner

        worker = runner.GPUWorker(
            SimpleNamespace(
                api_base_url="http://test",
                worker_token="token",
                workspace=tmp_path / "workspace",
                capabilities=["video_generation"],
                lstmsync_weights=tmp_path / "weights.onnx",
                hubert_model=tmp_path / "hubert",
                checkpoints=tmp_path / "checkpoints",
                lstmsync_batch_size=8,
            )
        )
        loaded = {}
        monkeypatch.setattr(shutil, "which", lambda _binary: "/usr/bin/tool")

        def reject_font_bundle():
            raise RuntimeError("font hash mismatch")

        monkeypatch.setattr(runner, "validate_font_bundle", reject_font_bundle)
        try:
            with pytest.raises(RuntimeError, match="font hash mismatch"):
                worker._load_configured_capabilities(loaded)
        finally:
            await worker.client.aclose()

        assert loaded == {}

    @pytest.mark.asyncio
    async def test_generation_models_load_once_from_acceptance_paths(
        self, monkeypatch, tmp_path
    ):
        from types import SimpleNamespace

        import worker.runner as runner

        calls = {"asr": 0, "rewrite": 0, "tts": 0}

        class ASR:
            def __init__(self, model_size, device, model_path):
                assert (model_size, device) == ("turbo", "cuda")
                assert model_path == "/models/whisper/turbo.pt"

            def _load_model(self):
                calls["asr"] += 1

        class Rewrite:
            def __init__(self, model_name, device):
                assert (model_name, device) == ("/models/qwen", "cuda")

            def _load_model(self):
                calls["rewrite"] += 1

        class TTS:
            def __init__(self, model_name, cache_dir, device):
                assert model_name == "/models/cosyvoice"
                assert cache_dir == tmp_path / "workspace" / "tts_cache"
                assert device == "cuda"
                calls["tts"] += 1

        monkeypatch.setattr(runner, "WhisperAdapter", ASR, raising=False)
        monkeypatch.setattr(runner, "QwenAdapter", Rewrite, raising=False)
        monkeypatch.setattr(runner, "CosyVoiceAdapter", TTS, raising=False)
        monkeypatch.setenv("WHISPER_MODEL", "turbo")
        monkeypatch.setenv("WHISPER_MODEL_FILE", "/models/whisper/turbo.pt")
        monkeypatch.setenv("QWEN_MODEL", "/models/qwen")
        monkeypatch.setenv("COSYVOICE_MODEL", "/models/cosyvoice")

        worker = runner.GPUWorker(
            SimpleNamespace(
                api_base_url="http://test",
                worker_token="token",
                workspace=tmp_path / "workspace",
            )
        )
        try:
            worker._load_generation_models()
            worker._load_generation_models()
        finally:
            await worker.client.aclose()

        assert set(worker.generation_models) == {"asr", "rewrite", "tts"}
        assert calls == {"asr": 1, "rewrite": 1, "tts": 1}


class TestDockerfileCmd:
    """Dockerfile CMD must remain worker.runner module"""

    def test_dockerfile_cmd_uses_worker_runner_module(self):
        """Dockerfile.worker CMD is python -m worker.runner"""
        dockerfile = Path(__file__).parent.parent.parent / "infra" / "gpu" / "Dockerfile.worker"
        content = dockerfile.read_text(encoding="utf-8")

        assert 'CMD ["python", "-m", "worker.runner"]' in content

    def test_dockerfile_copies_moxing_lstmsync_func_onnx(self):
        """Dockerfile must copy moxing/lstmsync_func_onnx.py for runtime import"""
        dockerfile = Path(__file__).parent.parent.parent / "infra" / "gpu" / "Dockerfile.worker"
        content = dockerfile.read_text(encoding="utf-8")

        assert "moxing/lstmsync_func_onnx.py" in content, (
            "Dockerfile must copy moxing/lstmsync_func_onnx.py imported at runtime"
        )

    def test_worker_declares_the_avatar_opencv_dependency(self):
        pyproject = Path(__file__).parent.parent / "pyproject.toml"
        assert '"opencv-python-headless==4.12.0.88"' in pyproject.read_text(
            encoding="utf-8"
        )


class TestComposeHealthcheck:
    """Compose healthcheck must use stdlib urllib.request, not requests"""

    def test_compose_healthcheck_uses_urllib_not_requests(self):
        """docker-compose.gpu.yml healthcheck uses urllib.request and does not use requests library"""
        compose_file = Path(__file__).parent.parent.parent / "infra" / "gpu" / "docker-compose.gpu.yml"
        content = compose_file.read_text(encoding="utf-8")

        assert "urllib.request" in content, "Healthcheck must use stdlib urllib.request"
        assert "import requests" not in content, "Healthcheck must not use requests library"
        assert "requests.get" not in content, "Healthcheck must not use requests library"

    def test_compose_uses_canonical_environment_names(self):
        """docker-compose.gpu.yml uses KOUBOO_API_URL and MAX_CONCURRENT_TASKS"""
        compose_file = Path(__file__).parent.parent.parent / "infra" / "gpu" / "docker-compose.gpu.yml"
        content = compose_file.read_text(encoding="utf-8")

        assert "KOUBOO_API_URL" in content
        assert "MAX_CONCURRENT_TASKS" in content
        assert (
            "WORKER_CAPABILITIES: "
            "${WORKER_CAPABILITIES:-asr,rewrite,tts,avatar,lipsync,render,video_generation}"
            in content
        )

    def test_compose_requires_available_vram_mib(self):
        """docker-compose.gpu.yml must require AVAILABLE_VRAM_MIB from host environment"""
        compose_file = Path(__file__).parent.parent.parent / "infra" / "gpu" / "docker-compose.gpu.yml"
        content = compose_file.read_text(encoding="utf-8")

        assert "AVAILABLE_VRAM_MIB:" in content, "Compose must forward AVAILABLE_VRAM_MIB"
        assert "${AVAILABLE_VRAM_MIB:?" in content, (
            "Compose must require AVAILABLE_VRAM_MIB with :? syntax, not provide a default"
        )

    def test_compose_build_context_is_repository_root(self):
        """docker-compose.gpu.yml build context must be repository root to access moxing/"""
        compose_file = Path(__file__).parent.parent.parent / "infra" / "gpu" / "docker-compose.gpu.yml"
        content = compose_file.read_text(encoding="utf-8")

        assert "context: ../.." in {line.strip() for line in content.splitlines()}, (
            "Build context must be repository root (../..) to access moxing/ directory"
        )
        assert "dockerfile: infra/gpu/Dockerfile.worker" in content, (
            "Dockerfile path must be relative to repository root"
        )

    def test_env_example_documents_positive_available_vram_mib(self):
        """.env.example must document AVAILABLE_VRAM_MIB with a positive integer value"""
        env_example = Path(__file__).parent.parent / ".env.example"
        content = env_example.read_text(encoding="utf-8")

        for line in content.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "AVAILABLE_VRAM_MIB=" in stripped:
                _, value_part = stripped.split("=", 1)
                vram_value = int(value_part.strip())
                assert vram_value > 0, f"AVAILABLE_VRAM_MIB must be positive, found: {vram_value}"
                return

        raise AssertionError("AVAILABLE_VRAM_MIB assignment not found in .env.example")

    def test_env_example_uses_safe_heartbeat_interval(self):
        env_example = Path(__file__).parent.parent / ".env.example"

        assert "HEARTBEAT_INTERVAL=15" in env_example.read_text(encoding="utf-8")


class TestLeaseSafeExecution:
    """Work loop must not settle after cancellation signal"""

    def test_runner_has_no_direct_user_url_download_path(self):
        """All input asset downloads must pass through the task lease route."""
        runner_path = Path(__file__).parent.parent / "worker" / "runner.py"
        source = runner_path.read_text(encoding="utf-8")

        assert 'input_data["audio_url"]' not in source
        assert 'f"/assets/{asset_id}/download"' not in source

    @pytest.mark.asyncio
    async def test_execute_task_passes_worker_and_lease_identity(
        self, tmp_path, monkeypatch
    ):
        from types import SimpleNamespace

        import worker.task_handlers as task_handlers
        from worker.runner import GPUWorker

        config = SimpleNamespace(
            worker_id="worker-001",
            api_base_url="http://test",
            worker_token="token",
            workspace=tmp_path / "workspace",
            s3_endpoint="http://s3",
            s3_access_key="key",
            s3_secret_key="secret",
            s3_bucket="bucket",
        )
        worker = GPUWorker(config)
        worker.current_lease_token = "lease-001"
        captured = {}

        async def handler(ctx, input_data):
            captured["worker_id"] = ctx.worker_id
            captured["lease_token"] = ctx.lease_token
            return {"ok": True}

        monkeypatch.setitem(task_handlers.HANDLERS, "asr", handler)
        try:
            result = await worker._execute_task(
                {
                    "task_id": 42,
                    "task_type": "video_generation",
                    "required_capability": "asr",
                    "input_data": {},
                }
            )
        finally:
            await worker.client.aclose()

        assert result == {"ok": True}
        assert captured == {
            "worker_id": "worker-001",
            "lease_token": "lease-001",
        }

    @pytest.mark.asyncio
    async def test_work_loop_checks_cancellation_before_complete(self, tmp_path, monkeypatch):
        """Work loop checks cancel_event before calling _complete_task"""
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from worker.runner import GPUWorker

        config = SimpleNamespace(
            worker_id="test-worker",
            api_base_url="http://test",
            worker_token="token",
            poll_interval=0,
            heartbeat_interval=0,
            lease_duration=300,
            capabilities=["lipsync"],
            model_versions={},
            available_vram_mib=8192,
            max_concurrency=1,
            lstmsync_weights=tmp_path / "weights",
            hubert_model=tmp_path / "hubert",
            checkpoints=tmp_path / "checkpoints",
            workspace=tmp_path / "workspace",
            s3_endpoint="http://s3",
            s3_access_key="key",
            s3_secret_key="secret",
            s3_bucket="bucket",
        )

        worker = GPUWorker(config)
        worker._claim_task = AsyncMock(return_value={"task_id": 42, "task_type": "video_generation", "input_data": {}})
        worker._execute_task = AsyncMock(return_value={"video_url": "https://example.com/out.mp4"})
        worker._complete_task = AsyncMock()
        worker._heartbeat_loop = AsyncMock()

        # Simulate cancellation signal set after execution but before complete
        async def set_cancel(*args, **kwargs):
            worker.cancel_event.set()
            return {"video_url": "https://example.com/out.mp4"}

        worker._execute_task = set_cancel

        try:
            await worker._work_loop()
        finally:
            await worker.client.aclose()

        # Complete should NOT be called because cancel_event was set
        worker._complete_task.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_work_loop_checks_cancellation_before_fail(self, tmp_path, monkeypatch):
        """Work loop checks cancel_event before calling _fail_task"""
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from worker.runner import GPUWorker

        config = SimpleNamespace(
            worker_id="test-worker",
            api_base_url="http://test",
            worker_token="token",
            poll_interval=0,
            heartbeat_interval=0,
            lease_duration=300,
            capabilities=["lipsync"],
            model_versions={},
            available_vram_mib=8192,
            max_concurrency=1,
            lstmsync_weights=tmp_path / "weights",
            hubert_model=tmp_path / "hubert",
            checkpoints=tmp_path / "checkpoints",
            workspace=tmp_path / "workspace",
            s3_endpoint="http://s3",
            s3_access_key="key",
            s3_secret_key="secret",
            s3_bucket="bucket",
        )

        worker = GPUWorker(config)
        worker._claim_task = AsyncMock(return_value={"task_id": 42, "task_type": "video_generation", "input_data": {}})
        worker._fail_task = AsyncMock()
        worker._heartbeat_loop = AsyncMock()

        # Simulate execution failure and cancellation signal
        async def fail_and_cancel(*args, **kwargs):
            worker.cancel_event.set()
            raise RuntimeError("execution failed")

        worker._execute_task = fail_and_cancel

        try:
            await worker._work_loop()
        finally:
            await worker.client.aclose()

        # Fail should NOT be called because cancel_event was set
        worker._fail_task.assert_not_awaited()


class TestDependencyCoherence:
    """Dependency installation has one coherent source: pyproject.toml via requirements.txt"""

    def test_requirements_txt_delegates_to_pyproject(self):
        """requirements.txt delegates to local project (e.g., contains '.') to avoid duplicate dependency lists"""
        gpu_worker_dir = Path(__file__).parent.parent
        requirements_file = gpu_worker_dir / "requirements.txt"

        assert requirements_file.exists(), "requirements.txt must exist for Docker installation"

        content = requirements_file.read_text(encoding="utf-8")
        lines = [
            line.strip()
            for line in content.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        # requirements.txt should delegate to pyproject.toml using "." or "-e ." as an exact entry
        assert "." in lines or "-e ." in lines, (
            "requirements.txt must delegate to pyproject.toml with exact '.' or '-e .' entry"
        )

    def test_dockerfile_installs_from_requirements_txt(self):
        """Dockerfile installs dependencies from requirements.txt after copying project metadata"""
        dockerfile = Path(__file__).parent.parent.parent / "infra" / "gpu" / "Dockerfile.worker"
        content = dockerfile.read_text(encoding="utf-8")

        assert "requirements.txt" in content, "Dockerfile must install from requirements.txt"
        # Dockerfile should copy pyproject.toml before installing requirements.txt
        assert "pyproject.toml" in content, "Dockerfile must copy pyproject.toml for local project installation"

    def test_dockerfile_uses_interpreter_bound_pip(self):
        """Dockerfile uses 'python -m pip install' to bind pip to the selected interpreter"""
        dockerfile = Path(__file__).parent.parent.parent / "infra" / "gpu" / "Dockerfile.worker"
        content = dockerfile.read_text(encoding="utf-8")

        assert "python -m pip install" in content, "Dockerfile must use 'python -m pip install' to bind pip to interpreter"
        # Ensure bare pip install is not used in RUN commands
        for line in content.splitlines():
            if line.strip().startswith("RUN") and "pip install" in line:
                assert "python -m pip install" in line, f"Found bare 'pip install' in: {line.strip()}"


class TestDockerImagePipMetadata:
    """Docker image pip metadata validation must succeed with the exact file layout"""

    def test_pip_metadata_validates_with_copied_layout(self, tmp_path):
        """pip install --dry-run succeeds when project metadata is valid for the Docker image's /app layout"""
        repo_root = Path(__file__).parent.parent.parent
        gpu_worker_dir = repo_root / "gpu_worker"

        # Create exact /app layout from Dockerfile
        app_dir = tmp_path / "app"
        app_dir.mkdir()

        # Copy pyproject.toml and requirements.txt to app root
        shutil.copy(gpu_worker_dir / "pyproject.toml", app_dir / "pyproject.toml")
        shutil.copy(gpu_worker_dir / "requirements.txt", app_dir / "requirements.txt")

        # Copy worker/ directory
        shutil.copytree(gpu_worker_dir / "worker", app_dir / "worker")

        # Copy moxing/lstmsync_func_onnx.py
        moxing_dir = app_dir / "moxing"
        moxing_dir.mkdir()
        shutil.copy(repo_root / "moxing" / "lstmsync_func_onnx.py", moxing_dir / "lstmsync_func_onnx.py")

        # Run pip install --dry-run to validate project metadata
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--dry-run",
                "--no-deps",
                "--no-build-isolation",
                "--ignore-requires-python",
                "-r",
                "requirements.txt",
            ],
            cwd=app_dir,
            capture_output=True,
            text=True,
        )

        combined_output = f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        assert result.returncode == 0, (
            f"pip metadata validation failed with return code {result.returncode}\n{combined_output}"
        )


class TestBackendSchemaPackaging:
    def test_dockerfile_copies_backend_app_schemas(self):
        dockerfile = Path(__file__).parent.parent.parent / "infra" / "gpu" / "Dockerfile.worker"
        lines = [
            " ".join(line.split()).lower()
            for line in dockerfile.read_text(encoding="utf-8").splitlines()
        ]
        init_copy = "copy backend/app/__init__.py ./app/__init__.py"
        renders_copy = "copy backend/app/renders/ ./app/renders/"
        projects_init_copy = "copy backend/app/projects/__init__.py ./app/projects/__init__.py"
        projects_copy = "copy backend/app/projects/scene_schemas.py ./app/projects/scene_schemas.py"
        pip_install = next(
            i for i, line in enumerate(lines) if "python -m pip install" in line
        )
        copy_args = [
            json.loads(line[5:]) if line[5:].startswith("[") else shlex.split(line)[1:]
            for line in lines
            if line.startswith("copy ")
        ]
        copy_sources = {
            source.rstrip("/")
            for args in copy_args
            for source in args[:-1]
            if not source.startswith("--")
        }

        assert init_copy in lines
        assert renders_copy in lines
        assert projects_init_copy in lines
        assert projects_copy in lines
        assert lines.index(init_copy) < pip_install
        assert lines.index(renders_copy) < pip_install
        assert lines.index(projects_init_copy) < pip_install
        assert lines.index(projects_copy) < pip_install
        assert "backend/app" not in copy_sources
