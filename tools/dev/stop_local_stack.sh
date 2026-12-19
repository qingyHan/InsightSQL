#!/usr/bin/env bash
# 覆盖本地 API/Web 开发进程停止入口，按端口清理进程。
set -uo pipefail

stop_port() {
  local port="$1"
  local pids
  pids=$(lsof -ti :"$port" 2>/dev/null || true)
  if [ -z "$pids" ]; then
    echo "端口 $port 未发现监听进程。"
    return
  fi
  for pid in $pids; do
    if kill "$pid" 2>/dev/null; then
      echo "已停止端口 $port 对应进程 PID=$pid"
    else
      echo "停止 PID=$pid 失败。"
    fi
  done
}

echo "停止 InsightSQL 本地运行栈..."
stop_port 8000
stop_port 5173
