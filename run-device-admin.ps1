param(
    [string]$CommandFile,
    [switch]$CheckOnly
)

$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
$elevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if ($CheckOnly) {
    [pscustomobject]@{
        User = $identity.Name
        Elevated = $elevated
        ElevationMethod = 'Windows UAC, per command file'
    } | ConvertTo-Json -Compress
    exit 0
}

if (-not $CommandFile) { throw 'Supply -CommandFile with the PowerShell task the owner requested.' }
$resolvedTask = (Resolve-Path -LiteralPath $CommandFile).ProviderPath
if ($resolvedTask.StartsWith('\\') -or [IO.Path]::GetExtension($resolvedTask) -ne '.ps1') {
    throw 'Use a local .ps1 command file.'
}

if ($elevated) {
    & $resolvedTask
    if (-not $?) { exit 1 }
    exit 0
}

# Windows shows UAC to the owner. Never bypass or programmatically approve it.
$shellPath = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
$launcherPath = $MyInvocation.MyCommand.Path
$arguments = '-NoProfile -File "{0}" -CommandFile "{1}"' -f $launcherPath, $resolvedTask
try {
    $process = Start-Process -FilePath $shellPath -ArgumentList $arguments -Verb RunAs -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw "Administrator task failed (exit $($process.ExitCode))." }
    Write-Output 'Administrator task completed.'
} catch {
    throw "Administrator task did not complete. Windows UAC approval is required. $($_.Exception.Message)"
}
