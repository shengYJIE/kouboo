#!/usr/bin/env bash
set -eu

release=
runtime_dir=/root/autodl-tmp/kouboo/runtime/gpu-worker
while [ "$#" -gt 0 ]; do
  case "$1" in
    --release) release=${2:?missing release}; shift 2 ;;
    --runtime-dir) runtime_dir=${2:?missing runtime directory}; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

release=$(readlink -f "${release:?--release is required}")
pid_file=$runtime_dir/worker.pid
[ -f "$pid_file" ] || { echo "worker is not running"; exit 0; }
pid=$(tr -d '\r\n' < "$pid_file")
case "$pid" in *[!0-9]*|'') echo "invalid worker PID" >&2; exit 1 ;; esac
if ! kill -0 "$pid" 2>/dev/null; then
  rm -f -- "$pid_file"
  echo "removed stale worker PID"
  exit 0
fi

cwd=$(readlink -f "/proc/$pid/cwd")
[ "$cwd" = "$release" ] || { echo "PID cwd does not match release" >&2; exit 1; }
cmdline=$(tr '\0' ' ' < "/proc/$pid/cmdline")
case "$cmdline" in *python*' -m worker.runner '*) ;; *) echo "PID is not the GPU worker" >&2; exit 1 ;; esac

kill -TERM "$pid"
for _ in $(seq 1 30); do
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f -- "$pid_file"
    echo "GPU worker stopped"
    exit 0
  fi
  sleep 1
done
echo "GPU worker did not stop after TERM" >&2
exit 1
