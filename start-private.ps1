param([switch]$Once)

$ErrorActionPreference = 'Continue'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $project '.venv-kokoro\Scripts\python.exe'
$log = Join-Path $project 'zuzu-service.log'

if (-not (Test-Path -LiteralPath $python)) {
    throw "The private Zuzu Python environment was not found."
}

Set-Location -LiteralPath $project
do {
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -LiteralPath $log -Value "[$stamp] starting private Zuzu"
    & $python (Join-Path $project 'server.py') *>> $log
    $exitCode = $LASTEXITCODE
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -LiteralPath $log -Value "[$stamp] private Zuzu exited with code $exitCode"
    if (-not $Once) { Start-Sleep -Seconds 3 }
} while (-not $Once)
