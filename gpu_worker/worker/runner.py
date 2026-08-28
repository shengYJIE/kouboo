"""GPU Worker runtime - registration, lease protocol, and task execution"""
import asyncio
import logging
import os
import signal
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, cast

import httpx

from worker.capabilities.asr.whisper_adapter import WhisperAdapter
from worker.capabilities.copywriting.qwen_adapter import QwenAdapter
from worker.capabilities.lipsync.lstmsync_adapter import create_lstmsync_runner
from worker.capabilities.lipsync.pipeline import LipsyncCancelled, execute_segmented_lipsync  # noqa: F401
from worker.capabilities.tts.cosyvoice_adapter import CosyVoiceAdapter
from worker.config import WorkerConfig
from worker.failures import FailureReport, classify_failure
from worker.health import HealthServer
from worker.media.ffmpeg import run_checked
from worker.media.font_registry import validate_font_bundle

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

LOST_LEASE_STATUS_CODES = {400, 401, 403, 404, 409, 410, 422}


def _json_native(value: Any) -> Any:
    """Convert model-library containers and scalars at the HTTP boundary."""
    if isinstance(value, dict):
        return {key: _json_native(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_native(item) for item in value]
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        return _json_native(tolist())
    return value


class TaskCancelled(RuntimeError):
    """Task was cooperatively cancelled by the backend"""

    pass


def detect_available_vram_mib(configured_mib: int) -> int:
    """Detect available VRAM or use configured override"""
    if configured_mib > 0:
        return configured_mib
    try:
        import torch

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA is not available")
        return torch.cuda.get_device_properties(0).total_memory // (1024 * 1024)
    except (ImportError, RuntimeError) as exc:
        raise ValueError(
            "AVAILABLE_VRAM_MIB must be positive when CUDA VRAM detection is unavailable"
        ) from exc


def detect_free_vram_mib() -> int | None:
    """Read current free VRAM without treating telemetry failure as task failure."""
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            check=True,
            text=True,
            timeout=5,
        )
        return int(result.stdout.splitlines()[0].strip())
    except (FileNotFoundError, IndexError, ValueError, subprocess.SubprocessError):
        return None


def _is_task_cancelled(response: httpx.Response) -> bool:
    """Check if response is the exact TASK_CANCELLED signal"""
    if response.status_code != 409:
        return False
    try:
        return response.json().get("detail", {}).get("code") == "TASK_CANCELLED"
    except (TypeError, ValueError):
        return False


class GPUWorker:
    """GPU Worker - registration, lease protocol, and task execution"""

    def __init__(self, config: WorkerConfig):
        self.config = config
        self.client = httpx.AsyncClient(
            base_url=config.api_base_url,
            headers={"X-Worker-Token": config.worker_token},
            timeout=30.0,
        )
        self.current_task_id: int | None = None
        self.current_lease_token: str | None = None
        self.current_progress = 0
        self.current_stage: str | None = None
        self.current_stage_progress = 0
        self.cancel_event = threading.Event()
        self.shutdown = False
        self.lstmsync_runner = None
        self.generation_models: dict[str, Any] = {}

    def _load_generation_models(self) -> None:
        if self.generation_models:
            return
        asr = WhisperAdapter(
            model_size=os.getenv("WHISPER_MODEL", "base"),
            device="cuda",
            model_path=os.getenv("WHISPER_MODEL_FILE"),
        )
        rewrite = QwenAdapter(model_name=os.getenv("QWEN_MODEL", "Qwen/Qwen3-4B"), device="cuda")
        asr._load_model()
        rewrite._load_model()
        tts = CosyVoiceAdapter(
            model_name=os.getenv("COSYVOICE_MODEL", "/models/Fun-CosyVoice3-0.5B-2512"),
            cache_dir=self.config.workspace / "tts_cache",
            device="cuda",
        )
        self.generation_models = {"asr": asr, "rewrite": rewrite, "tts": tts}

    def _load_configured_capabilities(
        self, loaded_capabilities: dict[str, bool]
    ) -> None:
        capabilities = set(self.config.capabilities)
        supported = {
            "asr",
            "rewrite",
            "tts",
            "avatar",
            "lipsync",
            "render",
            "video_generation",
        }
        media_capabilities = {
            "asr",
            "tts",
            "avatar",
            "lipsync",
            "render",
            "video_generation",
        }
        if capabilities & media_capabilities:
            for binary in ("ffmpeg", "ffprobe"):
                if shutil.which(binary) is None:
                    raise RuntimeError(f"{binary} is required by configured capabilities")

        if "avatar" in capabilities:
            from worker.capabilities.avatar.prepare import CV2_AVAILABLE

            if not CV2_AVAILABLE:
                raise RuntimeError("OpenCV is required by the avatar capability")

        if capabilities & {"render", "video_generation"}:
            validate_font_bundle()

        if capabilities & {"lipsync", "video_generation"}:
            logger.info("Loading LstmSync model...")
            self.lstmsync_runner = create_lstmsync_runner(
                cast(Path, self.config.lstmsync_weights),
                cast(Path, self.config.hubert_model),
                cast(Path, self.config.checkpoints),
                batch_size=self.config.lstmsync_batch_size,
            )
            logger.info("LstmSync model loaded successfully")

        if capabilities & {"asr", "rewrite", "tts", "video_generation"}:
            self._load_generation_models()

        for capability in capabilities & supported:
            loaded_capabilities[capability] = True

    async def start(self):
        """Start worker: load models, register, run work loop"""
        logger.info(f"Worker {self.config.worker_id} starting...")
        logger.info(f"API: {self.config.api_base_url}")

        # Start health server
        loaded_capabilities = {}
        health_server = HealthServer(
            port=getattr(self.config, "health_port", 8001),
            config=self.config,
            loaded_capabilities=loaded_capabilities,
            runtime_state=self,
        )
        health_server.start()
        logger.info(f"Health server listening on 127.0.0.1:{health_server.port}")

        try:
            # Load models
            self._load_configured_capabilities(loaded_capabilities)

            # Register signal handlers
            signal.signal(signal.SIGINT, self._signal_handler)
            signal.signal(signal.SIGTERM, self._signal_handler)

            # Register worker
            await self._register_until_ready()
            logger.info("Worker registered successfully")

            # Work loop
            while not self.shutdown:
                try:
                    await self._work_loop()
                except Exception as e:
                    logger.error(f"Work loop error: {e}", exc_info=True)
                    await asyncio.sleep(self.config.poll_interval)
        finally:
            health_server.stop()
            await self.client.aclose()
            logger.info("Worker stopped")

    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        logger.info(f"Received signal {signum}, shutting down...")
        self.shutdown = True

    async def _register_worker(self) -> None:
        """Register worker with backend"""
        response = await self.client.post(
            "/worker/register",
            json={
                "worker_id": self.config.worker_id,
                "capabilities": self.config.capabilities,
                "model_versions": self.config.model_versions,
                "available_vram_mib": self.config.available_vram_mib,
                "max_concurrency": self.config.max_concurrency,
            },
        )
        response.raise_for_status()

    async def _register_until_ready(self) -> None:
        """Register with retry on transient errors"""
        while not self.shutdown:
            try:
                await self._register_worker()
                return
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code < 500:
                    raise
                logger.error("Worker registration server error: %s", exc)
            except httpx.RequestError as exc:
                logger.error("Worker registration connection error: %s", exc)
            await asyncio.sleep(self.config.poll_interval)
        raise RuntimeError("Worker stopped before registration completed")

    async def _work_loop(self):
        """Work loop: claim task → execute → complete/fail"""
        task = await self._claim_task()
        if not task:
            await asyncio.sleep(self.config.poll_interval)
            return

        self.current_task_id = task["task_id"]
        logger.info(f"Claimed task {self.current_task_id}")

        heartbeat_task = asyncio.create_task(self._heartbeat_loop())

        try:
            result = await self._execute_task(task)

            # Check cancellation before settling
            if self.cancel_event.is_set():
                logger.info(f"Task {task['task_id']} cancelled before completion")
                return

            try:
                await self._complete_task(task["task_id"], result)
            except (httpx.HTTPStatusError, httpx.RequestError):
                logger.error("Task %s completion report failed", task["task_id"])
                return
            logger.info(f"Task {task['task_id']} completed")

        except TaskCancelled:
            logger.info(f"Task {task['task_id']} cancelled")

        except LipsyncCancelled:
            logger.info(f"Task {task['task_id']} cancelled at segment boundary")

        except Exception as e:
            logger.error(f"Task {task['task_id']} failed: {e}", exc_info=True)

            # Check cancellation before settling failure
            if self.cancel_event.is_set():
                logger.info(f"Task {task['task_id']} cancelled before failure report")
                return

            try:
                await self._fail_task(task["task_id"], classify_failure(e))
            except TaskCancelled:
                logger.info(f"Task {task['task_id']} cancelled during failure report")

        finally:
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
            self.current_task_id = None
            self.current_lease_token = None
            self.current_progress = 0
            self._set_stage(None, 0)

    async def _claim_task(self) -> dict[str, Any] | None:
        """Claim a task from the backend"""
        try:
            response = await self.client.post(
                "/worker/claim",
                json={
                    "worker_id": self.config.worker_id,
                    "lease_duration_seconds": self.config.lease_duration,
                    "capabilities": self.config.capabilities,
                },
            )
            if response.status_code == 404:
                return None
            response.raise_for_status()
            task = response.json()

            # Validate lease token
            lease_token = task.get("lease_token")
            if not lease_token or not isinstance(lease_token, str):
                logger.error(f"Invalid lease token in claim response: {lease_token}")
                return None

            from worker.task_handlers import HANDLERS

            required_capability = task.get("required_capability")
            task_type = task.get("task_type")
            capability = required_capability or (
                "video_generation" if task_type == "video_generation" else None
            )
            if (
                not isinstance(capability, str)
                or capability not in self.config.capabilities
                or capability not in HANDLERS
            ):
                logger.error("Claimed task has an unavailable capability")
                return None

            self.current_lease_token = lease_token
            self.current_progress = 0
            self._set_stage("queued" if capability == "video_generation" else None, 0)
            self.cancel_event.clear()
            return task
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 404:
                logger.error(f"Failed to claim task: {e}")
            return None

    async def _heartbeat_once(self, progress: int | None = None) -> bool:
        """Send one heartbeat and check for cancellation"""
        response = await self.client.post(
            f"/worker/tasks/{self.current_task_id}/heartbeat",
            json={
                "worker_id": self.config.worker_id,
                "lease_token": self.current_lease_token,
                "progress": self.current_progress if progress is None else progress,
                "stage": self.current_stage,
                "stage_progress": self.current_stage_progress,
                "available_vram_mib": self.free_vram_mib(),
                "lease_duration_seconds": self.config.lease_duration,
            },
        )
        if _is_task_cancelled(response):
            self.cancel_event.set()
            return False
        if response.status_code in LOST_LEASE_STATUS_CODES:
            self.cancel_event.set()
            return False
        response.raise_for_status()
        return True

    async def _heartbeat_loop(self):
        """Heartbeat loop with cancellation detection"""
        try:
            while True:
                if self.current_task_id:
                    try:
                        keep_running = await self._heartbeat_once(self.current_progress)
                        if not keep_running:
                            logger.info(f"Task {self.current_task_id} cancelled via heartbeat")
                            break
                        logger.debug(f"Heartbeat sent for task {self.current_task_id}")
                    except Exception as e:
                        logger.error(f"Heartbeat failed: {e}")
                await asyncio.sleep(self.config.heartbeat_interval)
        except asyncio.CancelledError:
            pass

    def _set_progress(self, value: int) -> None:
        """Keep processing progress monotonic and below terminal completion."""
        self.current_progress = max(self.current_progress, min(int(value), 99))

    def _set_stage(self, stage: str | None, progress: int) -> None:
        self.current_stage = stage
        self.current_stage_progress = max(0, min(int(progress), 100))

    def free_vram_mib(self) -> int | None:
        return detect_free_vram_mib()

    async def _execute_task(self, task: dict[str, Any]) -> dict[str, Any]:
        """Execute task by dispatching to capability handler"""
        from worker.task_handlers import HANDLERS, HandlerContext
        from worker.storage import StorageClient

        task_id = task["task_id"]
        input_data = task["input_data"]

        # Determine effective capability
        required_capability = task.get("required_capability")
        task_type = task["task_type"]

        # Resolve capability: prefer required_capability, fallback to task_type for legacy
        if required_capability:
            capability = required_capability
        elif task_type == "video_generation":
            # Legacy: video_generation task_type without capability
            capability = "video_generation"
        else:
            raise ValueError(f"Task has no required_capability and unsupported task_type: {task_type}")

        # Validate capability is in handler dictionary
        if capability not in HANDLERS:
            raise ValueError(f"Unknown capability: {capability}")

        logger.info(f"Executing task {task_id} capability={capability}")

        # Prepare workspace
        task_workspace = self.config.workspace / f"task_{task_id}"
        task_workspace.mkdir(parents=True, exist_ok=True)

        try:
            # Build storage client if S3 config exists (test compatibility)
            storage = None
            endpoint = getattr(self.config, "s3_endpoint", None)
            access_key = getattr(self.config, "s3_access_key", None)
            secret_key = getattr(self.config, "s3_secret_key", None)
            bucket = getattr(self.config, "s3_bucket", None)
            if endpoint and access_key and secret_key and bucket:
                storage = StorageClient(
                    endpoint=endpoint,
                    access_key=access_key,
                    secret_key=secret_key,
                    bucket=bucket,
                    region=getattr(self.config, "s3_region", "cn-beijing"),
                )

            # Build models dict
            models = dict(self.generation_models)
            if hasattr(self.config, 'lstmsync_weights'):
                models["lstmsync_weights"] = self.config.lstmsync_weights
            if hasattr(self.config, 'hubert_model'):
                models["hubert_model"] = self.config.hubert_model
            if hasattr(self.config, 'checkpoints'):
                models["checkpoints"] = self.config.checkpoints
            if self.lstmsync_runner is not None:
                models["lstmsync_runner"] = self.lstmsync_runner

            # Build handler context
            ctx = HandlerContext(
                task_id=task_id,
                workspace=task_workspace,
                storage=storage,
                models=models,
                cancel_check=self.cancel_event.is_set,
                backend_client=self.client,
                worker_id=self.config.worker_id,
                lease_token=self.current_lease_token,
                progress_update=self._set_progress,
                stage_update=self._set_stage,
            )

            # Dispatch to handler
            handler = HANDLERS[capability]
            result = await handler(ctx, input_data)

            # Cleanup workspace
            self._cleanup_workspace(task_workspace)

            return result

        except Exception:
            self._cleanup_workspace(task_workspace)
            raise

    async def _normalize_media(
        self, video_path: Path, audio_path: Path, output_video: Path, output_audio: Path
    ):
        """Normalize media to LstmSync requirements"""
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-r",
            "25",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-an",
            str(output_video),
        ]
        run_checked(cmd, run=subprocess.run)

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(audio_path),
            "-ar",
            "16000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(output_audio),
        ]
        run_checked(cmd, run=subprocess.run)

        logger.info("Media normalized successfully")

    async def _upload_to_oss(self, video_path: Path, task_id: int) -> str:
        """Upload video to OSS and return URL"""
        from worker.storage import StorageClient

        endpoint = self.config.s3_endpoint
        access_key = self.config.s3_access_key
        secret_key = self.config.s3_secret_key
        bucket = self.config.s3_bucket
        if not endpoint or not access_key or not secret_key or not bucket:
            raise RuntimeError("S3 storage is not configured")
        storage = StorageClient(
            endpoint,
            access_key,
            secret_key,
            bucket,
            region=self.config.s3_region,
        )

        s3_key = f"outputs/task_{task_id}/output.mp4"
        return await storage.upload_to_s3(video_path, s3_key, "video/mp4")

    def _cleanup_workspace(self, workspace: Path):
        """Clean up workspace directory"""
        import shutil

        try:
            if workspace.exists():
                shutil.rmtree(workspace)
                logger.info(f"Cleaned up workspace: {workspace}")
        except Exception as e:
            logger.error(f"Failed to clean up workspace: {e}")
        finally:
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except (ImportError, RuntimeError) as error:
                logger.warning("CUDA cache cleanup skipped: %s", error)

    async def _complete_task(self, task_id: int, output_data: dict[str, Any]):
        """Mark task as completed"""
        response = await self.client.post(
            f"/worker/tasks/{task_id}/complete",
            json={
                "worker_id": self.config.worker_id,
                "lease_token": self.current_lease_token,
                "output_data": _json_native(output_data),
            },
        )
        if _is_task_cancelled(response):
            self.cancel_event.set()
            raise TaskCancelled("Task cancelled during completion")
        if response.status_code in LOST_LEASE_STATUS_CODES:
            self.cancel_event.set()
            raise TaskCancelled("Lease lost during completion")
        response.raise_for_status()

    async def _fail_task(self, task_id: int, report: FailureReport):
        """Mark task as failed"""
        response = await self.client.post(
            f"/worker/tasks/{task_id}/fail",
            json={
                "worker_id": self.config.worker_id,
                "lease_token": self.current_lease_token,
                "error_message": report.message[:2000],
                "error_code": report.error_code,
                "retryable": report.retryable,
            },
        )
        if _is_task_cancelled(response):
            self.cancel_event.set()
            raise TaskCancelled("Task cancelled during failure report")
        if response.status_code in LOST_LEASE_STATUS_CODES:
            self.cancel_event.set()
            raise TaskCancelled("Lease lost during failure report")
        response.raise_for_status()


async def main():
    """Main entrypoint"""
    try:
        config = WorkerConfig.from_env()

        # Perform VRAM detection at runtime if needed
        if config.available_vram_mib == 0:
            config.available_vram_mib = detect_available_vram_mib(0)

        # Validate capability requirements
        errors = config.validate_capability_requirements()
        if errors:
            for error in errors:
                logger.error(error)
            sys.exit(1)

        worker = GPUWorker(config)
        await worker.start()
    except KeyboardInterrupt:
        logger.info("Worker interrupted")
    except Exception as e:
        logger.error(f"Worker failed: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
