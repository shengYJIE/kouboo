from pathlib import Path


ROOT = Path(__file__).parents[2]
START = ROOT / "scripts" / "start-gpu-worker.sh"
STOP = ROOT / "scripts" / "stop-gpu-worker.sh"
STATUS = ROOT / "scripts" / "status-gpu-worker.sh"
DEPLOY = ROOT / "scripts" / "deploy-gpu-process.ps1"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_start_script_enforces_release_env_and_gpu_safety():
    script = read(START)
    assert "/root/autodl-tmp/kouboo/releases" in script
    assert "--release" in script
    assert "--env-file" in script
    assert "SNAPSHOT_COMMIT" in script
    assert "umask 077" in script
    assert "stat -c %a" in script
    assert '"600"' in script
    assert "nvidia-smi" in script
    for model_var in (
        "WHISPER_MODEL",
        "WHISPER_MODEL_FILE",
        "QWEN_MODEL",
        "COSYVOICE_MODEL",
        "COSYVOICE_SOURCE",
        "MATCHA_SOURCE",
    ):
        assert model_var in script
    assert 'echo "127.0.0.1:$health_port is already in use"' in script
    assert "import socket" in script
    assert "ss -" not in script
    assert "nohup setsid" in script
    assert 'cd "$release"' in script
    assert " -m worker.runner " in script
    assert "kill -0" in script


def test_start_script_waits_for_loopback_port_release():
    script = read(START)
    assert "port_available=false" in script
    assert "for _ in $(seq 1 30); do" in script
    assert "port_available=true" in script
    assert '[ "$port_available" = true ]' in script


def test_start_script_passes_configured_health_port_to_probe():
    script = read(START)
    assert 'PORT="$health_port" "$python" - <<\'PY\'' in script
    assert 'int(os.environ["PORT"])' in script


def test_stop_script_owns_pid_before_term():
    script = read(STOP)
    assert "pkill" not in script
    assert "killall" not in script
    assert "/proc/$pid/cwd" in script
    assert "/proc/$pid/cmdline" in script
    assert " -m worker.runner " in script
    assert "kill -TERM" in script
    assert "kill -KILL" not in script


def test_status_script_requires_pid_identity_and_loopback_health():
    script = read(STATUS)
    assert "kill -0" in script
    assert "/proc/$pid/cwd" in script
    assert "/proc/$pid/cmdline" in script
    assert "--env-file" in script
    assert 'health_port=${WORKER_HEALTH_PORT:-8001}' in script
    assert 'http://127.0.0.1:$health_port/health' in script
    assert '"ready": true' in script


def test_deploy_script_is_dry_run_by_default_and_uses_slim_archive():
    script = read(DEPLOY)
    assert "[switch]$Apply" in script
    assert "author_package/checkpoints.zip" in script
    assert "Get-FileHash" in script
    assert "SNAPSHOT_COMMIT" in script
    assert "scp" in script
    assert "start-gpu-worker.sh" in script
    assert "Remove-Item -Recurse" not in script
    assert "git clean" not in script


def test_deploy_normalizes_windows_env_line_endings_before_remote_dry_run():
    script = read(DEPLOY)
    normalize = script.index("sed -i 's/\\r$//' '$remoteEnv'")
    dry_run = script.index("start-gpu-worker.sh")
    assert normalize < dry_run
