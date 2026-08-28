from pathlib import Path


ROOT = Path(__file__).parents[2]
START = ROOT / "scripts" / "start-acceptance-tunnel.ps1"
STOP = ROOT / "scripts" / "stop-acceptance-tunnel.ps1"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_start_tunnel_uses_only_approved_loopback_hops():
    script = read(START)
    assert "-L 28080:127.0.0.1:18080" in script
    assert "-L 19000:127.0.0.1:19000" in script
    assert "-R 18080:127.0.0.1:28080" in script
    assert "-R 19000:127.0.0.1:19000" in script
    assert "-p 25428 root@connect.westd.seetacloud.com" in script
    assert "-WindowStyle Hidden" in script
    assert "http://127.0.0.1:28080/health/live" in script
    assert "http://127.0.0.1:18080/health/live" in script
    assert script.count("http://127.0.0.1:19000/minio/health/live") == 2
    assert "-L 80:" not in script
    assert "-R 80:" not in script
    assert "-L 443:" not in script
    assert "-R 443:" not in script


def test_tunnel_state_is_private_and_pid_scoped():
    start = read(START)
    stop = read(STOP)
    assert "Set-Acl" in start
    assert "local.pid" in start
    assert "reverse.pid" in start
    assert "Get-CimInstance Win32_Process" in stop
    assert "Stop-Process -Id" in stop
    assert "Stop-Process -Name" not in stop
    assert "taskkill" not in stop.lower()
