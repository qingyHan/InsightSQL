#!/usr/bin/env bash
# 覆盖本地 API/Web 开发栈启动入口，并初始化 demo 数据。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BACKEND_PATH="$ROOT/apps/api"
FRONTEND_PATH="$ROOT/apps/web"
RUNTIME_PATH="$ROOT/runtime"
LOG_PATH="$RUNTIME_PATH/logs"
HEALTH_URL="http://127.0.0.1:8000/health"
BOOTSTRAP_URL="http://127.0.0.1:8000/api/datasources/demo-enterprise-bootstrap-runs"

mkdir -p "$LOG_PATH"

PYTHON_EXE="${PYTHON:-$BACKEND_PATH/.venv/bin/python}"
if [ ! -x "$PYTHON_EXE" ]; then
  PYTHON_EXE="${PYTHON:-python3}"
fi
NPM_EXE="${NPM:-npm}"

echo "启动 InsightSQL 本地开发栈..."
echo "后端目录: $BACKEND_PATH"
echo "前端目录: $FRONTEND_PATH"
echo "Python: $PYTHON_EXE"
echo "NPM: $NPM_EXE"

CONTAINER_READY=false
CONTAINER_RUNTIME="${INSIGHTSQL_CONTAINER_RUNTIME:-}"
LOCAL_SYSTEM_DB_PATH="$RUNTIME_PATH/local-stack-system.db"
LOCAL_SYSTEM_DB_URL="sqlite:///$LOCAL_SYSTEM_DB_PATH"

if [ -z "$CONTAINER_RUNTIME" ]; then
  if command -v podman &>/dev/null; then
    CONTAINER_RUNTIME="podman"
  elif command -v docker &>/dev/null; then
    CONTAINER_RUNTIME="docker"
  fi
fi

# Try starting dependency containers with the selected runtime.
if [ -n "$CONTAINER_RUNTIME" ] && command -v "$CONTAINER_RUNTIME" &>/dev/null; then
  echo "尝试使用 $CONTAINER_RUNTIME 启动本地 PostgreSQL / Redis / MySQL 容器..."
  if "$CONTAINER_RUNTIME" compose -f "$ROOT/infra/docker/docker-compose.yml" up -d postgres redis mysql-demo 2>/dev/null; then
    CONTAINER_READY=true
  else
    echo "本地数据库 / Redis 容器启动失败，后端可能无法按企业栈启动。"
  fi
else
  echo "容器运行时不可用，后端切换到本地 sqlite + thread/memory runtime 兜底启动。"
fi

# Set environment for SQLite fallback if no container runtime is available.
BACKEND_ENV=()
if [ "$CONTAINER_READY" = false ]; then
  export INSIGHTSQL_SYSTEM_DATABASE_URL="$LOCAL_SYSTEM_DB_URL"
  export INSIGHTSQL_EVENT_BROKER_BACKEND="memory"
  export INSIGHTSQL_SCHEDULER_LOCK_BACKEND="thread"
  export INSIGHTSQL_SCHEDULER_MODE="thread"
fi

# Start backend（subshell + cd 与 PowerShell 版 -WorkingDirectory 对齐）
(
  cd "$BACKEND_PATH"
  PYTHONPATH="$ROOT:$BACKEND_PATH" exec "$PYTHON_EXE" -m uvicorn app.main:app --port 8000
) >"$LOG_PATH/backend-dev.out.log" 2>"$LOG_PATH/backend-dev.err.log" &
BACKEND_PID=$!

# Start frontend：必须 cd 到 $FRONTEND_PATH，否则 npm 在仓库根找不到 package.json
# 立即 ENOENT exit，导致 5173 不监听（fix: PowerShell 版用 -WorkingDirectory）。
(
  cd "$FRONTEND_PATH"
  exec "$NPM_EXE" run dev -- --host 127.0.0.1 --port 5173
) < /dev/null >"$LOG_PATH/frontend-dev.out.log" 2>"$LOG_PATH/frontend-dev.err.log" &
FRONTEND_PID=$!

echo ""
echo "已尝试启动后端与前端。"
echo "后端 PID: $BACKEND_PID"
echo "前端 PID: $FRONTEND_PID"
echo "后端健康检查: http://127.0.0.1:8000/health"
echo "前端页面: http://127.0.0.1:5173"
echo "API 根路径: http://127.0.0.1:8000/api"
echo "日志目录: $LOG_PATH"
echo ""

# Wait for backend health
BACKEND_HEALTHY=false
for attempt in $(seq 1 40); do
  sleep 0.75
  if curl -s --max-time 3 "$HEALTH_URL" 2>/dev/null | grep -q '"app"'; then
    BACKEND_HEALTHY=true
    break
  fi
done

if [ "$BACKEND_HEALTHY" = true ]; then
  if [ "$CONTAINER_READY" = true ]; then
    echo "后端健康检查通过，尝试自动初始化 MySQL 演示数据源..."
    RESPONSE=$(curl -s -X POST "$BOOTSTRAP_URL" \
      -H "Content-Type: application/json" \
      -H "X-User-Id: demo-admin" \
      -H "X-User-Role: admin" \
      -d '{"force_rebuild": false}' \
      --max-time 180 2>/dev/null || true)
    if echo "$RESPONSE" | grep -q "datasource_name"; then
      echo "演示数据源已就绪。"
    else
      echo "自动初始化演示数据源失败，你仍可在页面“数据源”页手动点击初始化。"
    fi
  else
    echo "后端已在 sqlite 兜底模式启动，跳过 MySQL 演示数据源自动初始化。"
  fi
else
  echo "后端在预期时间内未通过健康检查，已跳过自动初始化演示数据源。"
fi

# Wait for frontend (vite dev server warmup ~3-5s)
FRONTEND_READY=false
FRONTEND_URL="http://127.0.0.1:5173/"
for attempt in $(seq 1 30); do
  sleep 0.5
  http_code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 2 "$FRONTEND_URL" 2>/dev/null || echo "000")
  if [ "$http_code" = "200" ]; then
    FRONTEND_READY=true
    break
  fi
done

if [ "$FRONTEND_READY" = true ]; then
  echo "前端已就绪（vite dev server 监听 5173）。"
else
  echo "⚠️  前端在预期时间内未就绪，请检查 $LOG_PATH/frontend-dev.err.log"
  echo "    常见原因：npm install 未执行 / package.json 路径错误 / 5173 端口被占用"
fi

echo ""
echo "建议接着执行："
echo "  PYTHONPATH=apps/api:. $PYTHON_EXE tools/dev/verify_runtime_stack.py"
echo "  PYTHONPATH=apps/api:. $PYTHON_EXE tools/dev/verify_event_broker.py --backend auto"
echo "  PYTHONPATH=apps/api:. $PYTHON_EXE tools/dev/verify_scheduler_runtime.py"
echo ""
if [ "$CONTAINER_READY" = false ]; then
  cat <<'EOF'
说明（SQLite fallback 模式预期行为，非 bug）：
  - verify_event_broker    exit 1：Redis 未启动 → 进程内 memory 兜底，跨实例广播未激活
  - verify_scheduler_runtime exit 1：scheduler 默认未启用（INSIGHTSQL_SCHEDULER_ENABLED=false）
  这 2 个 exit 1 在本地兜底模式属正常；要让它们全绿需要：
    1. 使用 Podman 或 Docker Compose 启动 Redis
    2. INSIGHTSQL_SCHEDULER_ENABLED=true 起后端
EOF
fi
