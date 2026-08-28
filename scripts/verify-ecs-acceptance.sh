#!/usr/bin/env bash
set -eu

release=
archive=
archive_sha256=
env_file=
apply=false
while [ "$#" -gt 0 ]; do
  case "$1" in
    --release) release=${2:?missing release}; shift 2 ;;
    --archive) archive=${2:?missing archive}; shift 2 ;;
    --sha256) archive_sha256=${2:?missing sha256}; shift 2 ;;
    --env-file) env_file=${2:?missing env file}; shift 2 ;;
    --apply) apply=true; shift ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

release=$(readlink -f "${release:?--release is required}")
archive=$(readlink -f "${archive:?--archive is required}")
env_file=$(readlink -f "${env_file:?--env-file is required}")
case "$release" in /opt/kouboo-acceptance/releases/*) ;; *) echo "invalid release root" >&2; exit 2 ;; esac
commit=$(basename "$release")
case "$commit" in *[!0-9a-f]*|'') echo "invalid release commit" >&2; exit 2 ;; esac
[ "${#commit}" -eq 40 ] || { echo "release commit must be 40 characters" >&2; exit 2; }
[ -f "$release/SNAPSHOT_COMMIT" ] || { echo "missing SNAPSHOT_COMMIT" >&2; exit 2; }
[ "$(tr -d '\r\n' < "$release/SNAPSHOT_COMMIT")" = "$commit" ] || { echo "snapshot mismatch" >&2; exit 2; }
[ -f "$archive" ] || { echo "archive is missing" >&2; exit 2; }
case "$archive_sha256" in *[!0-9a-f]*|'') echo "invalid archive SHA-256" >&2; exit 2 ;; esac
[ "${#archive_sha256}" -eq 64 ] || { echo "archive SHA-256 must be 64 characters" >&2; exit 2; }
printf '%s  %s\n' "$archive_sha256" "$archive" | sha256sum -c -
[ -f "$env_file" ] || { echo "env file is missing" >&2; exit 2; }
[ "$(stat -c %a "$env_file")" = "600" ] || { echo "env file mode must be 600" >&2; exit 2; }
grep -Fxq "KOUBOO_COMMIT=$commit" "$env_file" || { echo "env commit mismatch" >&2; exit 2; }

docker version >/dev/null
docker compose version >/dev/null
[ "$(df -Pk /opt | awk 'NR == 2 {print $4}')" -ge 5242880 ] || { echo "less than 5 GiB free" >&2; exit 1; }
compose_file=$release/infra/compose/docker-compose.ecs-acceptance.yml
[ -f "$compose_file" ] || { echo "acceptance compose is missing" >&2; exit 2; }
compose() {
  docker compose --project-name kouboo-ecs-acceptance --env-file "$env_file" -f "$compose_file" "$@"
}
compose config -q

baseline=$(docker ps --format '{{.Names}}' | grep '^digital-human-ecs-' | sort || true)
for port in 15432 16379 18080 18081 19000 19001; do
  if ss -H -ltn "sport = :$port" | grep -q .; then
    case "$port" in
      15432) expected_container=kouboo-acceptance-postgres ;;
      16379) expected_container=kouboo-acceptance-redis ;;
      18080) expected_container=kouboo-acceptance-backend ;;
      18081) expected_container=kouboo-acceptance-caddy ;;
      19000|19001) expected_container=kouboo-acceptance-minio ;;
    esac
    if [ "$apply" != true ] ||
       [ "$(docker inspect -f '{{.State.Running}}' "$expected_container" 2>/dev/null || true)" != true ]; then
      echo "acceptance port is occupied by an unexpected process: $port" >&2
      exit 1
    fi
  fi
done

if [ "$apply" = false ]; then
  echo "ECS acceptance remote dry-run passed for $commit"
  exit 0
fi

deployment_dir=/opt/kouboo-acceptance/deployments
[ -d "$deployment_dir" ] || { echo "deployment directory is missing" >&2; exit 2; }
deployment_record=$deployment_dir/$commit.json
[ ! -e "$deployment_record" ] || { echo "deployment record already exists" >&2; exit 1; }
timestamp=$(date -u +%Y-%m-%dT%H:%M:%SZ)
printf '{"commit":"%s","archive_sha256":"%s","started_at":"%s","status":"starting"}\n' \
  "$commit" "$archive_sha256" "$timestamp" > "$deployment_record"

compose up -d acceptance-postgres acceptance-redis acceptance-minio
compose run --rm acceptance-minio-init
compose build acceptance-backend
compose run --rm acceptance-backend alembic upgrade head
compose up -d acceptance-backend
for _ in $(seq 1 60); do
  curl --fail --silent http://127.0.0.1:18080/health/ready >/dev/null && break
  sleep 2
done
curl --fail --silent http://127.0.0.1:18080/health/live >/dev/null
curl --fail --silent http://127.0.0.1:18080/health/ready >/dev/null
compose up -d acceptance-caddy
for _ in $(seq 1 30); do
  curl --fail --silent http://127.0.0.1:18081/health/ready >/dev/null && break
  sleep 1
done
curl --fail --silent http://127.0.0.1:18081/health/ready >/dev/null

for port in 15432 16379 18080 18081 19000 19001; do
  listeners=$(ss -H -ltn "sport = :$port" | awk '{print $4}' | sort -u)
  [ -n "$listeners" ] || { echo "missing acceptance listener: $port" >&2; exit 1; }
  while IFS= read -r listener; do
    case "$listener" in
      "127.0.0.1:$port"|"[::1]:$port") ;;
      *) echo "unexpected listener for acceptance port $port: $listener" >&2; exit 1 ;;
    esac
  done <<EOF
$listeners
EOF
done
after=$(docker ps --format '{{.Names}}' | grep '^digital-human-ecs-' | sort || true)
[ "$after" = "$baseline" ] || { echo "existing digital-human-ecs inventory changed" >&2; exit 1; }
printf '{"commit":"%s","archive_sha256":"%s","started_at":"%s","status":"healthy"}\n' \
  "$commit" "$archive_sha256" "$timestamp" > "$deployment_record"
echo "ECS acceptance apply passed for $commit"
