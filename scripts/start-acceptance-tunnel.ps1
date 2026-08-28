[CmdletBinding()]
param(
    [string]$StateDirectory = (Join-Path $env:LOCALAPPDATA 'Kouboo\acceptance-tunnel')
)

$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $StateDirectory | Out-Null
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$acl = New-Object System.Security.AccessControl.DirectorySecurity
$acl.SetAccessRuleProtection($true, $false)
$acl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($identity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
try {
    Set-Acl -LiteralPath $StateDirectory -AclObject $acl
} catch [System.Security.AccessControl.PrivilegeNotHeldException] {
    & icacls.exe $StateDirectory /inheritance:r /grant:r "${identity}:(OI)(CI)F" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw }
}

$localPidFile = Join-Path $StateDirectory 'local.pid'
$reversePidFile = Join-Path $StateDirectory 'reverse.pid'
foreach ($pidFile in @($localPidFile, $reversePidFile)) {
    if (Test-Path -LiteralPath $pidFile) {
        $oldPid = [int](Get-Content -Raw -LiteralPath $pidFile)
        if (Get-Process -Id $oldPid -ErrorAction SilentlyContinue) { throw "Tunnel process already exists: $oldPid" }
    }
}

$localArguments = '-N -o ExitOnForwardFailure=yes -L 28080:127.0.0.1:18080 -L 19000:127.0.0.1:19000 aliyun'
$reverseArguments = '-N -o ExitOnForwardFailure=yes -R 18080:127.0.0.1:28080 -R 19000:127.0.0.1:19000 -p 25428 root@connect.westd.seetacloud.com'
$local = Start-Process ssh -ArgumentList $localArguments -PassThru -WindowStyle Hidden
$reverse = Start-Process ssh -ArgumentList $reverseArguments -PassThru -WindowStyle Hidden
Set-Content -NoNewline -LiteralPath $localPidFile -Value $local.Id
Set-Content -NoNewline -LiteralPath $reversePidFile -Value $reverse.Id

try {
    $ready = $false
    foreach ($attempt in 1..30) {
        try {
            Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:28080/health/live' -TimeoutSec 2 | Out-Null
            Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:19000/minio/health/live' -TimeoutSec 2 | Out-Null
            $ready = $true
            break
        } catch { Start-Sleep -Seconds 1 }
    }
    if (-not $ready) { throw 'Local ECS tunnel health check failed' }
    ssh -p 25428 root@connect.westd.seetacloud.com 'curl --fail --silent http://127.0.0.1:18080/health/live >/dev/null && curl --fail --silent http://127.0.0.1:19000/minio/health/live >/dev/null'
    if ($LASTEXITCODE -ne 0) { throw 'RTX reverse tunnel health check failed' }
    Write-Host 'Acceptance tunnel is healthy on local 28080 and RTX 18080.'
} catch {
    foreach ($process in @($local, $reverse)) {
        if (Get-Process -Id $process.Id -ErrorAction SilentlyContinue) { Stop-Process -Id $process.Id }
    }
    throw
}
