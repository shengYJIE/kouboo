"""GPU Worker configuration from environment"""
import json
import os
from pathlib import Path


class WorkerConfig:
    """Worker configuration from environment variables"""

    def __init__(
        self,
        worker_id: str,
        api_base_url: str,
        worker_token: str,
        poll_interval: int,
        heartbeat_interval: int,
        lease_duration: int,
        capabilities: list[str],
        model_versions: dict[str, str],
        available_vram_mib: int,
        max_concurrency: int,
        health_port: int,
        lstmsync_batch_size: int,
        lstmsync_weights: Path | None,
        hubert_model: Path | None,
        checkpoints: Path | None,
        workspace: Path,
        s3_endpoint: str | None,
        s3_access_key: str | None,
        s3_secret_key: str | None,
        s3_bucket: str | None,
        s3_region: str,
    ):
        self.worker_id = worker_id
        self.api_base_url = api_base_url
        self.worker_token = worker_token
        self.poll_interval = poll_interval
        self.heartbeat_interval = heartbeat_interval
        self.lease_duration = lease_duration
        self.capabilities = capabilities
        self.model_versions = model_versions
        self.available_vram_mib = available_vram_mib
        self.max_concurrency = max_concurrency
        self.health_port = health_port
        self.lstmsync_batch_size = lstmsync_batch_size
        self.lstmsync_weights = lstmsync_weights
        self.hubert_model = hubert_model
        self.checkpoints = checkpoints
        self.workspace = workspace
        self.s3_endpoint = s3_endpoint
        self.s3_access_key = s3_access_key
        self.s3_secret_key = s3_secret_key
        self.s3_bucket = s3_bucket
        self.s3_region = s3_region

    @classmethod
    def from_env(cls) -> "WorkerConfig":
        """Parse configuration from environment variables"""
        # Required secrets
        worker_token = os.getenv("WORKER_TOKEN")
        if not worker_token:
            raise ValueError("WORKER_TOKEN environment variable is required")

        s3_endpoint = os.getenv("S3_ENDPOINT")
        if not s3_endpoint:
            raise ValueError("S3_ENDPOINT environment variable is required")

        s3_access_key = os.getenv("S3_ACCESS_KEY")
        if not s3_access_key:
            raise ValueError("S3_ACCESS_KEY environment variable is required")

        s3_secret_key = os.getenv("S3_SECRET_KEY")
        if not s3_secret_key:
            raise ValueError("S3_SECRET_KEY environment variable is required")

        s3_bucket = os.getenv("S3_BUCKET")
        if not s3_bucket:
            raise ValueError("S3_BUCKET environment variable is required")

        # API configuration
        api_base_url = (
            os.getenv("KOUBOU_WORKER_API_URL")
            or os.getenv("KOUBOO_API_URL")
            or os.getenv("KOUBOU_API_URL")
            or "http://localhost:8000"
        )

        # Worker identity
        worker_id = os.getenv("WORKER_ID", "worker-001")

        # Timing
        poll_interval = int(os.getenv("POLL_INTERVAL", "5"))
        heartbeat_interval = int(os.getenv("HEARTBEAT_INTERVAL", "15"))
        lease_duration = int(os.getenv("LEASE_DURATION", "300"))

        # Capabilities
        capabilities_str = os.getenv(
            "WORKER_CAPABILITIES",
            "asr,rewrite,tts,avatar,lipsync,render,video_generation",
        )
        capabilities = [cap.strip() for cap in capabilities_str.split(",") if cap.strip()]

        # Model paths - defer existence check to validation
        models_dir = Path(os.getenv("MODELS_DIR", "models"))
        lstmsync_weights = None
        hubert_model = None
        checkpoints = None

        if "lipsync" in capabilities or "video_generation" in capabilities:
            lstmsync_weights_str = os.getenv("LSTMSYNC_WEIGHTS")
            if lstmsync_weights_str:
                lstmsync_weights = Path(lstmsync_weights_str)
            else:
                lstmsync_weights = models_dir / "256.m.onnx"

            hubert_model_str = os.getenv("HUBERT_MODEL")
            if hubert_model_str:
                hubert_model = Path(hubert_model_str)
            else:
                hubert_model = models_dir / "hubert"

            checkpoints_str = os.getenv("CHECKPOINTS")
            if checkpoints_str:
                checkpoints = Path(checkpoints_str)
            else:
                checkpoints = models_dir / "checkpoints"

        # Model versions
        model_versions_str = os.getenv("WORKER_MODEL_VERSIONS")
        if model_versions_str:
            model_versions = json.loads(model_versions_str)
        else:
            model_versions = {"lstmsync": lstmsync_weights.name if lstmsync_weights else "256.m.onnx"}

        # VRAM - parse config but defer CUDA detection
        available_vram_mib = int(os.getenv("AVAILABLE_VRAM_MIB", "0"))

        # Concurrency
        max_concurrency = int(os.getenv("MAX_CONCURRENT_TASKS", "1"))

        # Health endpoint; defaults to the production loopback port.
        health_port = int(os.getenv("WORKER_HEALTH_PORT", "8001"))

        lstmsync_batch_size = int(os.getenv("LSTMSYNC_BATCH_SIZE", "4"))

        # Workspace
        workspace = Path(os.getenv("WORKSPACE", "workspace"))

        # S3 region
        s3_region = os.getenv("S3_REGION", "cn-beijing")

        # Validate parsed configuration
        if not capabilities:
            raise ValueError("WORKER_CAPABILITIES must not be empty")

        if not isinstance(model_versions, dict):
            raise ValueError("WORKER_MODEL_VERSIONS must be a dict")

        if max_concurrency < 1:
            raise ValueError("MAX_CONCURRENT_TASKS must be at least 1")

        if heartbeat_interval < 5 or heartbeat_interval > lease_duration / 3:
            raise ValueError(
                "HEARTBEAT_INTERVAL must be at least 5 and no more than one third of LEASE_DURATION"
            )

        if not 1 <= health_port <= 65535:
            raise ValueError("WORKER_HEALTH_PORT must be between 1 and 65535")

        if available_vram_mib < 0:
            raise ValueError("AVAILABLE_VRAM_MIB must not be negative")

        if not 1 <= lstmsync_batch_size <= 32:
            raise ValueError("LSTMSYNC_BATCH_SIZE must be between 1 and 32")

        return cls(
            worker_id=worker_id,
            api_base_url=api_base_url,
            worker_token=worker_token,
            poll_interval=poll_interval,
            heartbeat_interval=heartbeat_interval,
            lease_duration=lease_duration,
            capabilities=capabilities,
            model_versions=model_versions,
            available_vram_mib=available_vram_mib,
            max_concurrency=max_concurrency,
            health_port=health_port,
            lstmsync_batch_size=lstmsync_batch_size,
            lstmsync_weights=lstmsync_weights,
            hubert_model=hubert_model,
            checkpoints=checkpoints,
            workspace=workspace,
            s3_endpoint=s3_endpoint,
            s3_access_key=s3_access_key,
            s3_secret_key=s3_secret_key,
            s3_bucket=s3_bucket,
            s3_region=s3_region,
        )

    def validate_capability_requirements(self) -> list[str]:
        """Validate that required model paths exist for enabled capabilities"""
        errors = []

        if "lipsync" in self.capabilities or "video_generation" in self.capabilities:
            if not self.lstmsync_weights:
                errors.append("LSTMSYNC_WEIGHTS is required for lipsync capability")
            elif not self.lstmsync_weights.exists():
                errors.append(f"LSTMSYNC_WEIGHTS path does not exist: {self.lstmsync_weights}")

            if not self.hubert_model:
                errors.append("HUBERT_MODEL is required for lipsync capability")
            elif not self.hubert_model.exists():
                errors.append(f"HUBERT_MODEL path does not exist: {self.hubert_model}")

            if not self.checkpoints:
                errors.append("CHECKPOINTS is required for lipsync capability")
            elif not self.checkpoints.exists():
                errors.append(f"CHECKPOINTS path does not exist: {self.checkpoints}")

        return errors
