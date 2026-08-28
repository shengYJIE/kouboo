#!/usr/bin/env bash
set -eu

release=
env_file=
runtime_dir=/root/autodl-tmp/kouboo/runtime/gpu-worker
while [ "$#" -gt 0 ]; do
  case "$1" in
    --release) release=${2:?missing release}; shift 2 ;;
    --env-file) env_file=${2:?missing env file}; shift 2 ;;
    --runtime-dir) runtime_dir=${2:?missing runtime directory}; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

release=$(readlink -f "${release:?--release is required}")
if [ -n "$env_file" ]; then
  env_file=$(readlink -f "$env_file")
  [ -f "$env_file" ] || { echo "env file is missing" >&2; exit 2; }
  set -a
  . "$env_file"
  set +a
fi
health_port=${WORKER_HEALTH_PORT:-8001}
case "$health_port" in
  ''|*[!0-9]*) echo "WORKER_HEALTH_PORT must be numeric" >&2; exit 2 ;;
esac
if [ "$health_port" -lt 1 ] || [ "$health_port" -gt 65535 ]; then
  echo "WORKER_HEALTH_PORT must be between 1 and 65535" >&2
  exit 2
fi
pid_file=$runtime_dir/worker.pid
[ -f "$pid_file" ] || { echo "worker PID file is missing" >&2; exit 1; }
pid=$(tr -d '\r\n' < "$pid_file")
case "$pid" in *[!0-9]*|'') echo "invalid worker PID" >&2; exit 1 ;; esac
kill -0 "$pid" 2>/dev/null || { echo "worker PID is stale" >&2; exit 1; }
[ "$(readlink -f "/proc/$pid/cwd")" = "$release" ] || { echo "worker release mismatch" >&2; exit 1; }
cmdline=$(tr '\0' ' ' < "/proc/$pid/cmdline")
case "$cmdline" in *python*' -m worker.runner '*) ;; *) echo "worker command mismatch" >&2; exit 1 ;; esac
health=$(curl --fail --silent "http://127.0.0.1:$health_port/health")
printf '%s' "$health" | grep -Fq '"ready": true' || { echo "worker is not ready" >&2; exit 1; }
echo "GPU worker is ready: $pid"
