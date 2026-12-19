# 覆盖本地 API/Web 开发栈启动入口，并准备日志和运行目录。
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$backendPath = Join-Path $root 'apps/api'
$frontendPath = Join-Path $root 'apps/web'
$runtimePath = Join-Path $root 'runtime'
$logPath = Join-Path $runtimePath 'logs'
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $pythonCommand) {
  throw '未找到 Python。InsightSQL 需要 Python 3.12 或更高版本。'
}
if (-not $npmCommand) {
  throw '未找到 npm.cmd。请安装 Node.js 20 或更高版本。'
}
$pythonExe = $pythonCommand.Source
$npmExe = $npmCommand.Source
$uvCommand = Get-Command uv -ErrorAction SilentlyContinue
$viteCommand = Join-Path $frontendPath 'node_modules/.bin/vite.cmd'
if (-not (Test-Path -LiteralPath $viteCommand)) {
  throw '前端依赖不可用。请先在 apps/web 执行 npm ci；从 macOS 复制的 node_modules 不能在 Windows 复用。'
}
$originalPythonPath = $env:PYTHONPATH
$projectPythonPath = if ([string]::IsNullOrWhiteSpace($originalPythonPath)) {
  "$root;$backendPath"
} else {
  "$root;$backendPath;$originalPythonPath"
}

New-Item -ItemType Directory -Force -Path $logPath | Out-Null

$backendOut = Join-Path $logPath 'backend-dev.out.log'
$backendErr = Join-Path $logPath 'backend-dev.err.log'
$frontendOut = Join-Path $logPath 'frontend-dev.out.log'
$frontendErr = Join-Path $logPath 'frontend-dev.err.log'
$healthUrl = 'http://127.0.0.1:8000/health'
$bootstrapUrl = 'http://127.0.0.1:8000/api/datasources/demo-enterprise-bootstrap-runs'
$originalSystemDatabaseUrl = $env:INSIGHTSQL_SYSTEM_DATABASE_URL
$originalEventBrokerBackend = $env:INSIGHTSQL_EVENT_BROKER_BACKEND
$originalSchedulerLockBackend = $env:INSIGHTSQL_SCHEDULER_LOCK_BACKEND
$originalSchedulerMode = $env:INSIGHTSQL_SCHEDULER_MODE
$localSystemDbPath = Join-Path $runtimePath 'local-stack-system.db'
$localSystemDbUrl = 'sqlite:///' + ($localSystemDbPath -replace '\\', '/')
$containerReady = $false

Write-Host "启动 InsightSQL 本地开发栈..." -ForegroundColor Cyan
Write-Host "后端目录: $backendPath"
Write-Host "前端目录: $frontendPath"
Write-Host "Python: $pythonExe"
Write-Host "NPM: $npmExe"
Write-Host ("Python 环境: " + $(if ($uvCommand) { 'uv project environment' } else { '当前 python（建议安装 uv）' }))

$containerRuntimeName = $env:INSIGHTSQL_CONTAINER_RUNTIME
if ([string]::IsNullOrWhiteSpace($containerRuntimeName)) {
  if (Get-Command podman -ErrorAction SilentlyContinue) {
    $containerRuntimeName = 'podman'
  } elseif (Get-Command docker -ErrorAction SilentlyContinue) {
    $containerRuntimeName = 'docker'
  }
}
$containerExe = if ([string]::IsNullOrWhiteSpace($containerRuntimeName)) {
  $null
} else {
  Get-Command $containerRuntimeName -ErrorAction SilentlyContinue
}
if ($containerExe) {
  Write-Host "尝试使用 $containerRuntimeName 启动本地 PostgreSQL / Redis / MySQL 容器..." -ForegroundColor Cyan
  try {
    & $containerExe.Source compose -f (Join-Path $root 'infra/docker/docker-compose.yml') up -d postgres redis mysql-demo | Out-Null
    if ($LASTEXITCODE -eq 0) {
      $containerReady = $true
    } else {
      Write-Host "本地数据库 / Redis 容器启动失败（退出码 $LASTEXITCODE），后端切换到本地兜底模式。" -ForegroundColor Yellow
    }
  } catch {
    Write-Host "本地数据库 / Redis 容器启动失败，后端可能无法按企业栈启动。" -ForegroundColor Yellow
  }
}

if (-not $containerReady) {
  Write-Host "容器运行时不可用，后端切换到本地 sqlite + thread/memory runtime 兜底启动。" -ForegroundColor Yellow
  $env:INSIGHTSQL_SYSTEM_DATABASE_URL = $localSystemDbUrl
  $env:INSIGHTSQL_EVENT_BROKER_BACKEND = 'memory'
  $env:INSIGHTSQL_SCHEDULER_LOCK_BACKEND = 'thread'
  $env:INSIGHTSQL_SCHEDULER_MODE = 'thread'
}

$env:PYTHONPATH = $projectPythonPath
$backendFilePath = $pythonExe
$backendArguments = @('-m', 'uvicorn', 'app.main:app', '--port', '8000')
if ($uvCommand) {
  $backendFilePath = $uvCommand.Source
  $backendArguments = @(
    'run', '--project', $backendPath, 'python',
    '-m', 'uvicorn', 'app.main:app', '--port', '8000'
  )
}
$backendProcess = Start-Process `
  -FilePath $backendFilePath `
  -WorkingDirectory $backendPath `
  -ArgumentList $backendArguments `
  -RedirectStandardOutput $backendOut `
  -RedirectStandardError $backendErr `
  -PassThru

$env:PYTHONPATH = $originalPythonPath
$env:INSIGHTSQL_SYSTEM_DATABASE_URL = $originalSystemDatabaseUrl
$env:INSIGHTSQL_EVENT_BROKER_BACKEND = $originalEventBrokerBackend
$env:INSIGHTSQL_SCHEDULER_LOCK_BACKEND = $originalSchedulerLockBackend
$env:INSIGHTSQL_SCHEDULER_MODE = $originalSchedulerMode
$frontendProcess = Start-Process `
  -FilePath $npmExe `
  -WorkingDirectory $frontendPath `
  -ArgumentList @('run', 'dev', '--', '--host', '127.0.0.1', '--port', '5173') `
  -RedirectStandardOutput $frontendOut `
  -RedirectStandardError $frontendErr `
  -PassThru

Write-Host ""
Write-Host "已尝试启动后端与前端。" -ForegroundColor Green
Write-Host "后端 PID: $($backendProcess.Id)"
Write-Host "前端 PID: $($frontendProcess.Id)"
Write-Host "后端健康检查: http://127.0.0.1:8000/health"
Write-Host "前端页面: http://127.0.0.1:5173"
Write-Host "API 根路径: http://127.0.0.1:8000/api"
Write-Host "日志目录: $logPath"
Write-Host ""

$backendHealthy = $false
for ($attempt = 0; $attempt -lt 40; $attempt++) {
  Start-Sleep -Milliseconds 750
  try {
    $health = Invoke-RestMethod -Uri $healthUrl -Method Get -TimeoutSec 3
    if ($health.app) {
      $backendHealthy = $true
      break
    }
  } catch {
    # Continue waiting for backend readiness.
  }
}

if ($backendHealthy) {
  if ($containerReady) {
    Write-Host "后端健康检查通过，尝试自动初始化 MySQL 演示数据源..." -ForegroundColor Cyan
    try {
      $headers = @{
        'Content-Type' = 'application/json'
        'X-User-Id'    = 'demo-admin'
        'X-User-Role'  = 'admin'
      }
      $payload = @{ force_rebuild = $false } | ConvertTo-Json -Compress
      $bootstrap = Invoke-RestMethod -Uri $bootstrapUrl -Method Post -Headers $headers -Body $payload -TimeoutSec 180
      Write-Host ("演示数据源已就绪: {0} / {1}" -f $bootstrap.analytics.datasource_name, $bootstrap.raw.datasource_name) -ForegroundColor Green
    } catch {
      Write-Host "自动初始化演示数据源失败，你仍可在页面“数据源”页手动点击初始化。" -ForegroundColor Yellow
    }
  } else {
    Write-Host "后端已在 sqlite 兜底模式启动，跳过 MySQL 演示数据源自动初始化。" -ForegroundColor Yellow
  }
} else {
  Write-Host "后端在预期时间内未通过健康检查，已跳过自动初始化演示数据源。" -ForegroundColor Yellow
}

# Wait for frontend (vite dev server warmup ~3-5s)
$frontendReady = $false
$frontendUrl = 'http://127.0.0.1:5173/'
for ($attempt = 0; $attempt -lt 30; $attempt++) {
  Start-Sleep -Milliseconds 500
  try {
    $resp = Invoke-WebRequest -Uri $frontendUrl -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
    if ($resp.StatusCode -eq 200) {
      $frontendReady = $true
      break
    }
  } catch {
    # not ready yet, keep polling
  }
}

if ($frontendReady) {
  Write-Host "前端已就绪（vite dev server 监听 5173）。" -ForegroundColor Green
} else {
  Write-Host "⚠️  前端在预期时间内未就绪，请检查 $frontendErr" -ForegroundColor Yellow
  Write-Host "    常见原因：npm install 未执行 / package.json 路径错误 / 5173 端口被占用" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "建议接着执行：" -ForegroundColor Yellow
Write-Host "  `$env:PYTHONPATH='apps/api;.'; python tools/dev/verify_runtime_stack.py"
Write-Host "  `$env:PYTHONPATH='apps/api;.'; python tools/dev/verify_event_broker.py --backend auto"
Write-Host "  `$env:PYTHONPATH='apps/api;.'; python tools/dev/verify_scheduler_runtime.py"

if (-not $containerReady) {
  Write-Host ""
  Write-Host "说明（SQLite fallback 模式预期行为，非 bug）：" -ForegroundColor Cyan
  Write-Host "  - verify_event_broker    exit 1：Redis 未启动 → 进程内 memory 兜底，跨实例广播未激活"
  Write-Host "  - verify_scheduler_runtime exit 1：scheduler 默认未启用（INSIGHTSQL_SCHEDULER_ENABLED=false）"
  Write-Host "  这 2 个 exit 1 在本地兜底模式属正常；要让它们全绿需要："
  Write-Host "    1. 使用 Podman 或 Docker Compose 启动 Redis"
  Write-Host "    2. INSIGHTSQL_SCHEDULER_ENABLED=true 起后端"
}
