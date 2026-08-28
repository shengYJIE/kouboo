from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).parents[2]
DEPLOY = ROOT / "scripts" / "deploy-ecs-acceptance.ps1"
VERIFY = ROOT / "scripts" / "verify-ecs-acceptance.sh"
ATTRIBUTES = ROOT / ".gitattributes"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_deploy_requires_exact_commit_and_defaults_to_dry_run():
    script = read(DEPLOY)
    assert "^[0-9a-f]{40}$" in script
    assert "[switch]$Apply" in script
    assert "if (-not $Apply)" in script
    assert "Dry-run" in script
    assert "/opt/kouboo-acceptance/releases/$Commit" in script
    assert "author_package/checkpoints.zip" in script
    assert "Get-FileHash" in script
    assert "SNAPSHOT_COMMIT" in script


def test_dry_run_fails_explicitly_when_an_acceptance_port_is_occupied():
    script = read(DEPLOY)
    assert "do ! ss -H -ltn" not in script
    assert "do if ss -H -ltn" in script
    assert "acceptance port is occupied: `$port" in script
    assert "exit 1; fi; done" in script


def test_deploy_script_has_valid_powershell_syntax():
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    assert powershell is not None
    command = (
        "$tokens=$null; $errors=$null; "
        f"[System.Management.Automation.Language.Parser]::ParseFile('{DEPLOY}', "
        "[ref]$tokens, [ref]$errors) | Out-Null; "
        "if ($errors.Count) { $errors | ForEach-Object Message; exit 1 }"
    )
    result = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_archived_shell_scripts_are_forced_to_lf():
    attributes = read(ATTRIBUTES)
    assert "*.sh text eol=lf" in attributes
    assert b"\r" not in VERIFY.read_bytes()


def test_apply_uploads_private_env_and_verifies_archive():
    script = read(DEPLOY)
    assert "scp" in script
    assert "chmod 600" in script
    assert "sed -i 's/\\r$//'" in script
    assert "sha256sum" in script
    assert "verify-ecs-acceptance.sh" in script
    assert "env.acceptance" in script
    assert 'env.acceptance.$Commit' in script
    assert "Get-Content" not in script
    assert "Write-Host $" not in script


def test_deploy_has_no_destructive_cleanup_commands():
    combined = (read(DEPLOY) + read(VERIFY)).lower()
    for forbidden in (
        "down -v",
        "docker volume rm",
        "git clean",
        "reset --hard",
        "remove-item -recurse",
        "rm -rf",
        "rm -fr",
    ):
        assert forbidden not in combined


def test_remote_verifier_enforces_paths_ports_and_identity():
    script = read(VERIFY)
    assert "/opt/kouboo-acceptance/releases" in script
    assert "readlink -f" in script
    assert "sha256sum -c" in script
    assert "stat -c %a" in script
    assert '"600"' in script
    assert "docker compose version" in script
    for port in (15432, 16379, 18080, 18081, 19000, 19001):
        assert str(port) in script
    assert "digital-human-ecs" in script
    assert "deployments" in script
    assert "SNAPSHOT_COMMIT" in script
    assert "docker port" not in script
    assert "expected_container" in script
    assert "kouboo-acceptance-postgres" in script


def test_remote_verifier_accepts_only_ipv4_or_ipv6_loopback_listeners():
    script = read(VERIFY)
    assert '"127.0.0.1:$port"|"[::1]:$port"' in script
    assert 'unexpected listener for acceptance port' in script


def test_apply_order_is_data_migration_backend_caddy():
    script = read(VERIFY)
    data = script.index("acceptance-postgres acceptance-redis acceptance-minio")
    migration = script.index("alembic upgrade head")
    backend = script.index("up -d acceptance-backend")
    caddy = script.index("up -d acceptance-caddy")
    assert data < migration < backend < caddy
