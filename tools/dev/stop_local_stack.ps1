# 覆盖本地 API/Web 开发进程停止入口，按端口清理进程。
$ErrorActionPreference = 'Stop'

function Stop-PortProcess {
  param(
    [Parameter(Mandatory = $true)]
    [int]$Port
  )

  $connections = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
  if (-not $connections) {
    Write-Host "端口 $Port 未发现监听进程。" -ForegroundColor DarkYellow
    return
  }

  $processIds = $connections | Select-Object -ExpandProperty OwningProcess -Unique
  foreach ($processId in $processIds) {
    try {
      Stop-Process -Id $processId -Force -ErrorAction Stop
      Write-Host "已停止端口 $Port 对应进程 PID=$processId" -ForegroundColor Green
    } catch {
      Write-Host "停止 PID=$processId 失败：$($_.Exception.Message)" -ForegroundColor Red
    }
  }
}

Write-Host "停止 InsightSQL 本地运行栈..." -ForegroundColor Cyan
Stop-PortProcess -Port 8000
Stop-PortProcess -Port 5173
