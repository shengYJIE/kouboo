#!/usr/bin/env bash
set -eu
umask 077

release=
env_file=
python=/root/autodl-tmp/kouboo/envs/p0/bin/python
runtime_dir=/root/autodl-tmp/kouboo/runtime/gpu-worker
dry_run=false

while [ "$#" -gt 0 ]; do
  case "$1" in
    --release) release=${2:?missing release}; shift 2 ;;
    --env-file) env_file=${2:?missing env file}; shift 2 ;;
    --python) python=${2:?missing python}; shift 2 ;;
    --runtime-dir) runtime_dir=${2:?missing runtime directory}; shift 2 ;;
    --dry-run) dry_run=true; shift ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

release=$(readlink -f "${release:?--release is required}")
env_file=$(readlink -f "${env_file:?--env-file is required}")
case "$release" in
  /root/autodl-tmp/kouboo/releases/[0-9a-f][0-9a-f][0-9a-f][0-9a-f]*) ;;
  *) echo "release must be below /root/autodl-tmp/kouboo/releases" >&2; exit 2 ;;
esac
commit=$(basename "$release")
case "$commit" in
  *[!0-9a-f]*|'') echo "release name must be a commit" >&2; exit 2 ;;
esac
[ "${#commit}" -eq 40 ] || { echo "release commit must be 40 characters" >&2; exit 2; }
[ -f "$release/SNAPSHOT_COMMIT" ] || { echo "missing SNAPSHOT_COMMIT" >&2; exit 2; }
[ "$(tr -d '\r\n' < "$release/SNAPSHOT_COMMIT")" = "$commit" ] || { echo "snapshot marker mismatch" >&2; exit 2; }
[ -f "$env_file" ] || { echo "env file is missing" >&2; exit 2; }
[ "$(stat -c %a "$env_file")" = "600" ] || { echo "env file mode must be 600" >&2; exit 2; }
[ -x "$python" ] || { echo "python is not executable" >&2; exit 2; }

set -a
. "$env_file"
set +a
health_port=${WORKER_HEALTH_PORT:-8001}
case "$health_port" in
  ''|*[!0-9]*) echo "WORKER_HEALTH_PORT must be numeric" >&2; exit 2 ;;
esac
if [ "$health_port" -lt 1 ] || [ "$health_port" -gt 65535 ]; then
  echo "WORKER_HEALTH_PORT must be between 1 and 65535" >&2
  exit 2
fi
for required in WORKER_TOKEN S3_ENDPOINT S3_ACCESS_KEY S3_SECRET_KEY S3_BUCKET LSTMSYNC_WEIGHTS HUBERT_MODEL CHECKPOINTS WHISPER_MODEL WHISPER_MODEL_FILE QWEN_MODEL COSYVOICE_MODEL COSYVOICE_SOURCE MATCHA_SOURCE; do
  eval "value=\${$required:-}"
  [ -n "$value" ] || { echo "missing $required" >&2; exit 2; }
done
[ -f "$LSTMSYNC_WEIGHTS" ] || { echo "LSTMSYNC_WEIGHTS is missing" >&2; exit 2; }
[ -d "$HUBERT_MODEL" ] || { echo "HUBERT_MODEL is missing" >&2; exit 2; }
[ -d "$CHECKPOINTS" ] || { echo "CHECKPOINTS is missing" >&2; exit 2; }
[ -f "$WHISPER_MODEL_FILE" ] || { echo "WHISPER_MODEL_FILE is missing" >&2; exit 2; }
[ -d "$QWEN_MODEL" ] || { echo "QWEN_MODEL is missing" >&2; exit 2; }
[ -d "$COSYVOICE_MODEL" ] || { echo "COSYVOICE_MODEL is missing" >&2; exit 2; }
[ -d "$COSYVOICE_SOURCE" ] || { echo "COSYVOICE_SOURCE is missing" >&2; exit 2; }
[ -d "$MATCHA_SOURCE" ] || { echo "MATCHA_SOURCE is missing" >&2; exit 2; }
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader >/dev/null

mkdir -p "$runtime_dir" "$runtime_dir/logs"
pid_file=$runtime_dir/worker.pid
release_file=$runtime_dir/release
if [ -f "$pid_file" ]; then
  pid=$(tr -d '\r\n' < "$pid_file")
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    echo "worker is already running: $pid" >&2
    exit 1
  fi
  rm -f -- "$pid_file"
fi
port_available=false
for _ in $(seq 1 30); do
  if PORT="$health_port" "$python" - <<'PY'
import socket
import os

with socket.socket() as listener:
    try:
        listener.bind(("127.0.0.1", int(os.environ["PORT"])))
    except OSError:
        raise SystemExit(1)
PY
  then
    port_available=true
    break
  fi
  sleep 1
done
[ "$port_available" = true ] || { echo "127.0.0.1:$health_port is already in use" >&2; exit 1; }

if [ "$dry_run" = true ]; then
  echo "GPU worker dry-run passed for $commit"
  exit 0
fi

export PYTHONPATH="$release:$release/gpu_worker:$release/backend:$COSYVOICE_SOURCE:$MATCHA_SOURCE${PYTHONPATH:+:$PYTHONPATH}"
log_file=$runtime_dir/logs/worker-$commit.log
cd "$release"
# Equivalent entrypoint: python -m worker.runner
nohup setsid "$python" -m worker.runner >>"$log_file" 2>&1 &
pid=$!
printf '%s\n' "$pid" > "$pid_file.tmp"
mv "$pid_file.tmp" "$pid_file"
printf '%s\n' "$release" > "$release_file.tmp"
mv "$release_file.tmp" "$release_file"

for _ in $(seq 1 180); do
  kill -0 "$pid" 2>/dev/null || { echo "worker exited; see $log_file" >&2; exit 1; }
  if curl --fail --silent "http://127.0.0.1:$health_port/health" | grep -Fq '"ready": true'; then
    echo "GPU worker ready: $pid"
    exit 0
  fi
  sleep 1
done

echo "worker readiness timed out; see $log_file" >&2
kill -TERM "$pid" 2>/dev/null || true
exit 1
