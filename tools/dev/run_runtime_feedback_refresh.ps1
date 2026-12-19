# 覆盖 runtime feedback 刷新入口，生成反馈训练资产。
param(
    [switch]$UseDlcv,
    [string]$SystemDatabaseUrl
)

$ErrorActionPreference = "Stop"

function Invoke-CheckedCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Command,
        [Parameter(Mandatory = $true)]
        [string]$Label,
        [string]$WorkingDirectory = (Get-Location).Path
    )

    Write-Host "==> $Label"
    Write-Host ("    " + ($Command -join " "))
    Push-Location $WorkingDirectory
    try {
        & $Command[0] $Command[1..($Command.Length - 1)]
        if ($LASTEXITCODE -ne 0) {
            throw "$Label failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}

$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$pythonCommand = if ($UseDlcv) { @("conda", "run", "-n", "dlcv", "python") } else { @("python") }
$originalSystemDatabaseUrl = $env:INSIGHTSQL_SYSTEM_DATABASE_URL
$refreshSystemDatabaseUrl = if ($SystemDatabaseUrl) { $SystemDatabaseUrl } else { $originalSystemDatabaseUrl }

if ($refreshSystemDatabaseUrl) {
    $env:INSIGHTSQL_SYSTEM_DATABASE_URL = $refreshSystemDatabaseUrl
    Write-Host "Using system DB for refresh: $refreshSystemDatabaseUrl"
}

Invoke-CheckedCommand `
    -Command ($pythonCommand + @("-m", "evaluation.feedback.refresh_runtime_feedback_assets", "--output", "modeling/reports/runtime-feedback-export-refresh-latest.json")) `
    -Label "Refresh runtime feedback assets" `
    -WorkingDirectory $repoRoot

if ($originalSystemDatabaseUrl) {
    $env:INSIGHTSQL_SYSTEM_DATABASE_URL = $originalSystemDatabaseUrl
}
elseif (Test-Path Env:INSIGHTSQL_SYSTEM_DATABASE_URL) {
    Remove-Item Env:INSIGHTSQL_SYSTEM_DATABASE_URL
}

Write-Host "Runtime feedback refresh finished."
