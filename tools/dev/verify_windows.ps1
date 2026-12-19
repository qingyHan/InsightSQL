# 在不依赖 GNU Make 的 Windows 环境执行 batch0 等价验证。
param(
  [switch]$SkipBackendTests,
  [switch]$SkipFrontendTests
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$apiRoot = Join-Path $repoRoot 'apps/api'
$webRoot = Join-Path $repoRoot 'apps/web'
$uvCommand = Get-Command uv -ErrorAction SilentlyContinue
$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue

if (-not $uvCommand) {
  throw '未找到 uv。请先执行 `python -m pip install uv`，再运行 `uv sync --project apps/api --extra dev`。'
}
if (-not $npmCommand) {
  throw '未找到 npm.cmd。请安装 Node.js 20 或更高版本。'
}

function Invoke-CheckedCommand {
  param(
    [Parameter(Mandatory = $true)]
    [string]$Label,
    [Parameter(Mandatory = $true)]
    [string]$FilePath,
    [Parameter(Mandatory = $true)]
    [string[]]$ArgumentList,
    [Parameter(Mandatory = $true)]
    [string]$WorkingDirectory
  )

  Write-Host "==> $Label" -ForegroundColor Cyan
  Push-Location $WorkingDirectory
  try {
    & $FilePath @ArgumentList
    $commandExitCode = $LASTEXITCODE
  } finally {
    Pop-Location
  }
  if ($commandExitCode -ne 0) {
    throw "$Label 失败（退出码 $commandExitCode）。"
  }
}

$originalPythonPath = $env:PYTHONPATH
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = if ([string]::IsNullOrWhiteSpace($originalPythonPath)) {
  "$apiRoot;$repoRoot"
} else {
  "$apiRoot;$repoRoot;$originalPythonPath"
}

try {
  $uv = $uvCommand.Source
  $npm = $npmCommand.Source
  $rootPython = @('run', '--project', 'apps/api', 'python')

  Invoke-CheckedCommand -Label 'Repository structure' -FilePath $uv `
    -ArgumentList ($rootPython + @('tools/ci/check_repository_structure.py')) -WorkingDirectory $repoRoot
  Invoke-CheckedCommand -Label 'Test governance' -FilePath $uv `
    -ArgumentList ($rootPython + @('tools/ci/check_test_governance.py')) -WorkingDirectory $repoRoot
  Invoke-CheckedCommand -Label 'Backend lint' -FilePath $uv `
    -ArgumentList @('run', '--project', '.', 'ruff', 'check', '--no-cache', 'app', 'tests', '../../tools/ci') `
    -WorkingDirectory $apiRoot
  Invoke-CheckedCommand -Label 'Backend types' -FilePath $uv `
    -ArgumentList @('run', '--project', '.', 'mypy', '--no-incremental', 'app') -WorkingDirectory $apiRoot
  Invoke-CheckedCommand -Label 'OpenAPI synchronization' -FilePath $uv `
    -ArgumentList @('run', '--project', '.', 'python', '-m', 'scripts.export_openapi', '--check') `
    -WorkingDirectory $apiRoot
  Invoke-CheckedCommand -Label 'Python syntax' -FilePath $uv `
    -ArgumentList ($rootPython + @(
      'tools/ci/check_python_syntax.py', 'apps/api/app', 'apps/api/scripts',
      'apps/api/tests', 'evaluation', 'modeling', 'tools'
    )) -WorkingDirectory $repoRoot

  if (-not $SkipBackendTests) {
    Invoke-CheckedCommand -Label 'Backend tests' -FilePath $uv `
      -ArgumentList @('run', '--project', '.', 'pytest', '-q') -WorkingDirectory $apiRoot
  }

  Invoke-CheckedCommand -Label 'Frontend lint' -FilePath $npm `
    -ArgumentList @('run', 'lint') -WorkingDirectory $webRoot
  Invoke-CheckedCommand -Label 'Frontend OpenAPI types' -FilePath $npm `
    -ArgumentList @('run', 'check:types') -WorkingDirectory $webRoot
  if (-not $SkipFrontendTests) {
    Invoke-CheckedCommand -Label 'Frontend tests' -FilePath $npm `
      -ArgumentList @('run', 'test') -WorkingDirectory $webRoot
  }
  Invoke-CheckedCommand -Label 'Frontend build' -FilePath $npm `
    -ArgumentList @('run', 'build') -WorkingDirectory $webRoot
} finally {
  if ([string]::IsNullOrWhiteSpace($originalPythonPath)) {
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
  } else {
    $env:PYTHONPATH = $originalPythonPath
  }
}

Write-Host 'Windows batch0 等价验证全部通过。' -ForegroundColor Green
