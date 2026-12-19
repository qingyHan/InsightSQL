# 覆盖 delivery ready 刷新入口，串联可选 DLCV、full verify 和 Docker 构建。
param(
    [switch]$UseDlcv,
    [switch]$SkipFullVerify,
    [switch]$DockerBuild,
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
$apiUvPythonCommand = @("uv", "run", "--project", "apps/api", "python")
$pythonCommand = if ($UseDlcv) { @("conda", "run", "-n", "dlcv", "python") } else { $apiUvPythonCommand }
$originalSystemDatabaseUrl = $env:INSIGHTSQL_SYSTEM_DATABASE_URL
$refreshSystemDatabaseUrl = if ($SystemDatabaseUrl) { $SystemDatabaseUrl } else { $originalSystemDatabaseUrl }

if (-not $SkipFullVerify) {
    if (Test-Path Env:INSIGHTSQL_SYSTEM_DATABASE_URL) {
        Remove-Item Env:INSIGHTSQL_SYSTEM_DATABASE_URL
    }
    $fullVerifyArgs = @("tools/dev/full_verify.py")
    if ($DockerBuild) {
        $fullVerifyArgs += "--docker-build"
    }
    Invoke-CheckedCommand -Command ($pythonCommand + $fullVerifyArgs) -Label "Run full verify" -WorkingDirectory $repoRoot
}

if ($refreshSystemDatabaseUrl) {
    $env:INSIGHTSQL_SYSTEM_DATABASE_URL = $refreshSystemDatabaseUrl
    Write-Host "Using system DB for refresh: $refreshSystemDatabaseUrl"
}

Invoke-CheckedCommand `
    -Command ($pythonCommand + @("-m", "evaluation.feedback.refresh_runtime_feedback_assets", "--output", "modeling/reports/runtime-feedback-export-refresh-latest.json")) `
    -Label "Refresh delivery snapshots" `
    -WorkingDirectory $repoRoot

if ($originalSystemDatabaseUrl) {
    $env:INSIGHTSQL_SYSTEM_DATABASE_URL = $originalSystemDatabaseUrl
}
elseif (Test-Path Env:INSIGHTSQL_SYSTEM_DATABASE_URL) {
    Remove-Item Env:INSIGHTSQL_SYSTEM_DATABASE_URL
}

Write-Host "Delivery refresh finished."
