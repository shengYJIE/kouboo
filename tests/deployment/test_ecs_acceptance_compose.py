import re
from pathlib import Path


ROOT = Path(__file__).parents[2]
COMPOSE = ROOT / "infra" / "compose" / "docker-compose.ecs-acceptance.yml"
CADDY = ROOT / "infra" / "ecs" / "Caddyfile.acceptance"
ENV = ROOT / "infra" / "ecs" / "env.acceptance.example"
DOCKERFILE = ROOT / "infra" / "ecs" / "Dockerfile.backend"


def test_acceptance_ports_are_exact_and_loopback_only():
    text = COMPOSE.read_text(encoding="utf-8")
    assert text.count("network_mode: host") == 6
    assert "ports:" not in text
    for listener in (
        "127.0.0.1:15432",
        "127.0.0.1:16379",
        "127.0.0.1:18080",
        "127.0.0.1:19000",
        "127.0.0.1:19001",
    ):
        assert listener in text


def test_acceptance_resources_and_secrets_are_isolated():
    text = COMPOSE.read_text(encoding="utf-8")
    assert "name: kouboo-ecs-acceptance" in text
    assert "container_name: kouboo-acceptance-" in text
    assert "kouboo_acceptance" in text
    for name in (
        "POSTGRES_PASSWORD",
        "REDIS_PASSWORD",
        "SECRET_KEY",
        "GPU_WORKER_TOKEN",
        "MINIO_ROOT_USER",
        "MINIO_ROOT_PASSWORD",
        "KOUBOO_COMMIT",
    ):
        assert re.search(rf"\$\{{{name}:\?[^}}]+\}}", text)
    assert "kouboo-acceptance-postgres-data" in text
    assert "kouboo-acceptance-redis-data" in text
    assert "kouboo-acceptance-minio-data" in text
    assert "networks:" not in text
    assert "digital-human-ecs" not in text


def test_all_long_running_services_have_health_contracts():
    text = COMPOSE.read_text(encoding="utf-8")
    assert text.count("healthcheck:") == 5
    assert "service_completed_successfully" in text
    assert "/health/live" in text
    assert "/health/ready" in text
    assert "condition: service_healthy" in text
    assert "restart: \"no\"" in text
    assert "quay.io/minio/minio:RELEASE.2025-04-22T22-12-26Z" in text
    assert "quay.io/minio/mc:RELEASE.2025-04-16T18-13-26Z" in text
    assert "/minio/health/live" in text


def test_acceptance_caddy_is_plain_loopback_proxy():
    text = CADDY.read_text(encoding="utf-8")
    assert "http://127.0.0.1:18081" in text
    assert "bind 127.0.0.1" in text
    assert "reverse_proxy 127.0.0.1:18080" in text
    assert "/health/ready" in text
    assert "tls" not in text.lower()
    assert re.search(r"^:80\s*\{", text, re.MULTILINE) is None
    assert re.search(r"^:443\s*\{", text, re.MULTILINE) is None


def test_acceptance_env_has_placeholders_not_credentials():
    text = ENV.read_text(encoding="utf-8")
    assert "KOUBOO_COMMIT=" in text
    assert "POSTGRES_DB=kouboo_acceptance" in text
    assert "replace-me" in text
    assert "8.141.100.216" not in text


def test_backend_image_uses_real_liveness_endpoint():
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "FROM public.ecr.aws/docker/library/python:3.11-slim" in text
    assert "urllib.request.urlopen" in text
    assert "apt-get install -y --no-install-recommends ffmpeg" in text
    assert "curl" not in text
    assert "http://localhost:8000/health ||" not in text


def test_backend_runs_with_production_settings_validation():
    text = COMPOSE.read_text(encoding="utf-8")
    assert "ENVIRONMENT: production" in text
    assert "ENVIRONMENT: acceptance" not in text


def test_acceptance_uses_the_verified_public_registry():
    text = COMPOSE.read_text(encoding="utf-8")
    for image in (
        "public.ecr.aws/docker/library/postgres:16-alpine",
        "public.ecr.aws/docker/library/redis:7-alpine",
        "public.ecr.aws/docker/library/caddy:2-alpine",
    ):
        assert image in text


def test_data_network_avoids_unsupported_docker_internal_chain():
    text = COMPOSE.read_text(encoding="utf-8")
    assert "internal: true" not in text


def test_backend_build_uses_host_network_for_ecs_dns():
    text = COMPOSE.read_text(encoding="utf-8")
    assert "network: host" in text
    assert "urllib.request.urlopen" in text


def test_backend_build_uses_bounded_reachable_python_index():
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "--index-url https://mirrors.aliyun.com/pypi/simple/" in text
    assert "--timeout 30" in text
    assert "--retries 2" in text
