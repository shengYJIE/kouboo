[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[0-9a-f]{40}$')]
    [string]$Commit,
    [Parameter(Mandatory)]
    [string]$EnvFile,
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$repo = (git rev-parse --show-toplevel).Trim()
if ((git rev-parse $Commit).Trim() -ne $Commit) { throw 'Commit does not resolve exactly' }
if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) { throw 'EnvFile is missing' }

$artifactDir = Join-Path (Split-Path $repo -Parent) 'artifacts'
New-Item -ItemType Directory -Force -Path $artifactDir | Out-Null
$archive = Join-Path $artifactDir "$Commit.gpu.slim.tar.gz"
git archive --format=tar.gz -o $archive $Commit -- . ':(exclude)author_package/checkpoints.zip'
if ($LASTEXITCODE -ne 0) { throw 'git archive failed' }
$sha = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
$release = "/root/autodl-tmp/kouboo/releases/$Commit"
$remoteArchive = "/root/autodl-tmp/kouboo/$Commit.gpu.slim.tar.gz"
$remoteEnv = "/root/autodl-tmp/kouboo/runtime/$Commit/env.worker"

Write-Host "Commit: $Commit"
Write-Host "Archive SHA-256: $sha"
Write-Host "Release: $release"
if (-not $Apply) {
    Write-Host 'Dry-run only; no RTX files or processes changed.'
    return
}

ssh -p 25428 root@connect.westd.seetacloud.com "test ! -e '$release' && install -d -m 755 '$release' '/root/autodl-tmp/kouboo/runtime/$Commit'"
if ($LASTEXITCODE -ne 0) { throw 'remote release preflight failed' }
scp -P 25428 $archive "root@connect.westd.seetacloud.com:$remoteArchive"
if ($LASTEXITCODE -ne 0) { throw 'archive upload failed' }
scp -P 25428 $EnvFile "root@connect.westd.seetacloud.com:$remoteEnv"
if ($LASTEXITCODE -ne 0) { throw 'env upload failed' }

$remote = "set -eu; printf '%s  %s\n' '$sha' '$remoteArchive' | sha256sum -c -; tar -xzf '$remoteArchive' -C '$release'; printf '%s\n' '$Commit' > '$release/SNAPSHOT_COMMIT'; sed -i 's/\r$//' '$remoteEnv'; chmod 600 '$remoteEnv'; bash '$release/scripts/start-gpu-worker.sh' --release '$release' --env-file '$remoteEnv' --dry-run"
ssh -p 25428 root@connect.westd.seetacloud.com $remote
if ($LASTEXITCODE -ne 0) { throw 'remote GPU dry-run failed' }
Write-Host 'RTX candidate uploaded and dry-run verified. Start requires a separate command.'
