from pathlib import Path


ROOT = Path(__file__).parents[2]
COMPOSE = ROOT / "infra" / "compose" / "docker-compose.ecs-green.override.yml"
CADDY = ROOT / "infra" / "ecs" / "Caddyfile.production"
BACKUP = ROOT / "scripts" / "backup-production-green.sh"


def test_green_override_matches_production_runtime_contract():
    text = COMPOSE.read_text(encoding="utf-8")
    assert "public.ecr.aws/docker/library/postgres:16-alpine" in text
    assert "public.ecr.aws/docker/library/redis:7-alpine" in text
    assert "kouboo-acceptance-backend:${KOUBOO_COMMIT" in text
    assert "listen_addresses=127.0.0.1" in text
    assert '"25432"' in text
    assert "--bind 127.0.0.1 --port 26379" in text
    assert "REDIS_PASSWORD: ${REDIS_PASSWORD" in text
    assert '"127.0.0.1", "--port", "28000"' in text
    assert "/health/ready" in text


def test_production_caddy_terminates_https_for_api_domain():
    text = CADDY.read_text(encoding="utf-8")
    assert "api.huameiwenhua.cn" in text
    assert "protocols tls1.2 tls1.3" in text
    assert "reverse_proxy 127.0.0.1:28000" in text
    assert "Strict-Transport-Security" in text


def test_production_backup_validates_restored_snapshot():
    text = BACKUP.read_text(encoding="utf-8")
    assert 'pg_restore -p 25432 -U kouboo -d "$scratch"' in text
    assert 'row_to_json(t)::text' in text
    assert 'manifest.tsv' in text
    assert 'dropdb -p 25432 -U kouboo --if-exists "$scratch"' in text
