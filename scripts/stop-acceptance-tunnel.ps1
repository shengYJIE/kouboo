[CmdletBinding()]
param(
    [string]$StateDirectory = (Join-Path $env:LOCALAPPDATA 'Kouboo\acceptance-tunnel')
)

$ErrorActionPreference = 'Stop'
$records = @(
    @{ File = (Join-Path $StateDirectory 'local.pid'); Required = '-L 28080:127.0.0.1:18080' },
    @{ File = (Join-Path $StateDirectory 'reverse.pid'); Required = '-R 18080:127.0.0.1:28080' }
)
foreach ($record in $records) {
    if (-not (Test-Path -LiteralPath $record.File)) { continue }
    $pidValue = [int](Get-Content -Raw -LiteralPath $record.File)
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $pidValue"
    if ($process) {
        if ($process.Name -notin @('ssh.exe', 'ssh') -or $process.CommandLine -notlike "*$($record.Required)*") {
            throw "PID $pidValue is not an owned tunnel process"
        }
        Stop-Process -Id $pidValue
    }
    Remove-Item -LiteralPath $record.File -Force
}
Write-Host 'Acceptance tunnel stopped.'
