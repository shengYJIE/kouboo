[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[0-9a-f]{40}$')]
    [string]$Commit,
    [string]$EnvFile,
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$repo = (git rev-parse --show-toplevel).Trim()
if ((git rev-parse $Commit).Trim() -ne $Commit) { throw 'Commit does not resolve exactly' }
if ((git rev-parse HEAD).Trim() -ne $Commit) { throw 'Commit must equal the checked-out candidate HEAD' }

$artifactDir = Join-Path (Split-Path $repo -Parent) 'artifacts'
New-Item -ItemType Directory -Force -Path $artifactDir | Out-Null
$archive = Join-Path $artifactDir "$Commit.ecs.slim.tar.gz"
git archive --format=tar.gz -o $archive $Commit -- . ':(exclude)author_package/checkpoints.zip'
if ($LASTEXITCODE -ne 0) { throw 'git archive failed' }
$sha = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
$release = "/opt/kouboo-acceptance/releases/$Commit"
$remoteArchive = "/opt/kouboo-acceptance/releases/$Commit.tar.gz"
$remoteEnv = "/opt/kouboo-acceptance/shared/env.acceptance.$Commit"

Write-Host "Commit: $Commit"
Write-Host "Archive SHA-256: $sha"
Write-Host "Release: $release"
if (-not $Apply) {
    $preflight = "set -eu; docker version >/dev/null; docker compose version >/dev/null; test ! -e '$release'; for port in 15432 16379 18080 18081 19000 19001; do if ss -H -ltn `"sport = :`$port`" | grep -q .; then echo `"acceptance port is occupied: `$port`" >&2; exit 1; fi; done; df -h /opt"
    ssh aliyun $preflight
    if ($LASTEXITCODE -ne 0) { throw 'ECS read-only preflight failed' }
    Write-Host 'Dry-run passed; no remote directory, image, container, volume, or database changed.'
    return
}

if (-not $EnvFile -or -not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) { throw 'Apply requires an existing EnvFile' }
$prepare = "set -eu; test ! -e '$release'; test ! -e '$remoteEnv'; install -d -m 755 '/opt/kouboo-acceptance/releases' '/opt/kouboo-acceptance/deployments' '/opt/kouboo-acceptance/backups' '/opt/kouboo-acceptance/shared' '$release'"
ssh aliyun $prepare
if ($LASTEXITCODE -ne 0) { throw 'ECS release preflight failed' }
scp $archive "aliyun:$remoteArchive"
if ($LASTEXITCODE -ne 0) { throw 'archive upload failed' }
scp $EnvFile "aliyun:$remoteEnv"
if ($LASTEXITCODE -ne 0) { throw 'env upload failed' }

$extract = "set -eu; printf '%s  %s\n' '$sha' '$remoteArchive' | sha256sum -c -; tar -xzf '$remoteArchive' -C '$release'; printf '%s\n' '$Commit' > '$release/SNAPSHOT_COMMIT'; sed -i 's/\r$//' '$remoteEnv'; chmod 600 '$remoteEnv'; bash '$release/scripts/verify-ecs-acceptance.sh' --release '$release' --archive '$remoteArchive' --sha256 '$sha' --env-file '$remoteEnv' --apply"
ssh aliyun $extract
if ($LASTEXITCODE -ne 0) { throw 'ECS acceptance apply failed' }
Write-Host 'ECS isolated acceptance candidate is healthy.'
