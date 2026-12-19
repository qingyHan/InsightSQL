# 覆盖 training ops 刷新入口，生成训练运营报告和可选在线验证。
param(
    [switch]$UseDlcv,
    [switch]$Online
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
$backendRoot = Join-Path $repoRoot "apps/api"
$pythonCommand = if ($UseDlcv) { @("conda", "run", "-n", "dlcv", "python") } else { @("python") }

if ($Online) {
    $onlineScript = @'
from app.main import app
from tests.unit.api.test_query_api import ADMIN_HEADERS
from tests.utils.client import TestClient

with TestClient(app) as client:
    response = client.post("/api/training-ops/refresh-runs", headers=ADMIN_HEADERS)
    response.raise_for_status()
    print(response.json()["summary"])
'@
    Invoke-CheckedCommand `
        -Command ($pythonCommand + @("-c", $onlineScript)) `
        -Label "Refresh training ops summary online" `
        -WorkingDirectory $backendRoot
}
else {
    Write-Warning "Offline training ops refresh only rebuilds reports from current disk exports. It does not re-export runtime feedback/session assets from INSIGHTSQL_SYSTEM_DATABASE_URL."
    Write-Warning "If you want to align reports with the current system DB, run tools/dev/run_runtime_feedback_refresh.ps1 instead."
    Invoke-CheckedCommand `
        -Command ($pythonCommand + @("-m", "evaluation.workflows.refresh_training_ops_assets", "--output", "modeling/reports/training-ops-refresh-latest.json")) `
        -Label "Refresh training ops summary offline" `
        -WorkingDirectory $repoRoot
}

Write-Host "Training ops refresh finished."
