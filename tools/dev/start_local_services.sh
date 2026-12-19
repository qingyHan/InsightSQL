#!/usr/bin/env bash
# 覆盖本地开发依赖服务启动入口，启动 PostgreSQL 和 Redis。
# ==============================================================================
# InsightSQL 本机依赖服务启动脚本（macOS / Linux）
# ------------------------------------------------------------------------------
# 依赖（您机器上的实际安装路径）：
#   PostgreSQL: /usr/local/postgresql/bin/*
#   Redis:      /usr/local/redis/src/*
#   MySQL:      /usr/local/mysql/bin/*（通常已作为 launchd 服务运行）
#
# 数据目录：
#   PGDATA  = <repo>/runtime/pgdata
#   REDIS   = 默认内存，日志在 /tmp/redis.log
#
# 用法：bash tools/dev/start_local_services.sh
# ==============================================================================

set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

read_dotenv_value() {
  local key="$1"
  local file="$ROOT_DIR/.env"
  local line
  local value=""
  local found=0

  if [ ! -f "$file" ]; then
    return 0
  fi

  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    if [[ "$line" == "$key="* ]]; then
      value="${line#*=}"
      found=1
    fi
  done <"$file"

  if [ "$found" -eq 0 ]; then
    return 0
  fi

  if [[ "$value" == \"*\" && "$value" == *\" ]]; then
    value="${value:1:${#value}-2}"
  elif [[ "$value" == \'*\' && "$value" == *\' ]]; then
    value="${value:1:${#value}-2}"
  fi

  printf '%s' "$value"
}

database_url_password() {
  local url="${1:-}"

  if [ -z "$url" ]; then
    return 0
  fi

  if command -v python3 >/dev/null 2>&1; then
    python3 - "$url" <<'PY' || true
import sys
from urllib.parse import unquote, urlparse

parsed = urlparse(sys.argv[1])
print(unquote(parsed.password or ""), end="")
PY
  fi
}

sql_literal() {
  local value
  value=${1//\'/\'\'}
  printf "'%s'" "$value"
}

sql_identifier() {
  local value
  value=${1//\"/\"\"}
  printf '"%s"' "$value"
}

RUNTIME_DIR="${INSIGHTSQL_LOCAL_RUNTIME_DIR:-$ROOT_DIR/runtime}"
PGDATA="${INSIGHTSQL_LOCAL_PGDATA:-$RUNTIME_DIR/pgdata}"
PG_LOG="${INSIGHTSQL_LOCAL_PG_LOG:-$RUNTIME_DIR/pg.log}"

PG_BIN="${INSIGHTSQL_LOCAL_PG_BIN:-/usr/local/postgresql/bin}"
REDIS_BIN="${INSIGHTSQL_LOCAL_REDIS_BIN:-/usr/local/redis/src}"

PG_HOST="${INSIGHTSQL_LOCAL_PG_HOST:-${INSIGHTSQL_TEST_POSTGRES_HOST:-$(read_dotenv_value INSIGHTSQL_TEST_POSTGRES_HOST)}}"
PG_HOST="${PG_HOST:-127.0.0.1}"
PG_PORT="${INSIGHTSQL_LOCAL_PG_PORT:-${INSIGHTSQL_TEST_POSTGRES_PORT:-$(read_dotenv_value INSIGHTSQL_TEST_POSTGRES_PORT)}}"
PG_PORT="${PG_PORT:-5432}"
PG_DATABASE="${INSIGHTSQL_LOCAL_PG_DATABASE:-${INSIGHTSQL_TEST_POSTGRES_DATABASE:-$(read_dotenv_value INSIGHTSQL_TEST_POSTGRES_DATABASE)}}"
PG_DATABASE="${PG_DATABASE:-insightsql}"
PG_USER="${INSIGHTSQL_LOCAL_PG_USER:-${INSIGHTSQL_TEST_POSTGRES_USERNAME:-$(read_dotenv_value INSIGHTSQL_TEST_POSTGRES_USERNAME)}}"
PG_USER="${PG_USER:-insightsql}"

SYSTEM_DATABASE_URL="${INSIGHTSQL_SYSTEM_DATABASE_URL:-$(read_dotenv_value INSIGHTSQL_SYSTEM_DATABASE_URL)}"
SYSTEM_DATABASE_PASSWORD="$(database_url_password "$SYSTEM_DATABASE_URL")"
PG_PASSWORD="${INSIGHTSQL_LOCAL_PG_PASSWORD:-${INSIGHTSQL_TEST_POSTGRES_PASSWORD:-$(read_dotenv_value INSIGHTSQL_TEST_POSTGRES_PASSWORD)}}"
PG_PASSWORD="${PG_PASSWORD:-$SYSTEM_DATABASE_PASSWORD}"
PG_PASSWORD="${PG_PASSWORD:-insightsql}"

mkdir -p "$RUNTIME_DIR"

psql_connects() {
  local database="$1"
  local password="$2"

  PGPASSWORD="$password" "$PG_BIN/psql" \
    -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$database" \
    -c "SELECT 1" >/dev/null 2>&1
}

ensure_postgres_password() {
  if psql_connects postgres "$PG_PASSWORD"; then
    return 0
  fi

  if [ "$PG_PASSWORD" != "insightsql" ] && psql_connects postgres insightsql; then
    echo "  [auth] 将本地 PostgreSQL 用户密码同步为当前配置"
    local alter_sql
    alter_sql="ALTER USER $(sql_identifier "$PG_USER") WITH PASSWORD $(sql_literal "$PG_PASSWORD");"
    PGPASSWORD=insightsql "$PG_BIN/psql" \
      -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d postgres \
      -c "$alter_sql" >/dev/null 2>&1
  fi

  if ! psql_connects postgres "$PG_PASSWORD"; then
    echo "  [error] 无法使用当前 PostgreSQL 配置连接 postgres 数据库"
    exit 1
  fi
}

echo "=== [1/3] PostgreSQL @ $PG_HOST:$PG_PORT ==="
if [ ! -f "$PGDATA/PG_VERSION" ]; then
  echo "  [initdb] 首次初始化..."
  "$PG_BIN/initdb" \
    -D "$PGDATA" \
    -U "$PG_USER" \
    -E UTF8 --locale=C \
    --auth-local=trust --auth-host=md5 \
    --pwfile=<(printf '%s\n' "$PG_PASSWORD") >/dev/null 2>&1
  echo "  [initdb] 完成"
fi

if "$PG_BIN/pg_isready" -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" >/dev/null 2>&1; then
  echo "  [skip] 已在运行"
else
  "$PG_BIN/pg_ctl" -D "$PGDATA" -l "$PG_LOG" -o "-p $PG_PORT" start
  sleep 1
fi

# 创建数据库（幂等）
export PGPASSWORD="$PG_PASSWORD"
ensure_postgres_password
if ! psql_connects "$PG_DATABASE" "$PG_PASSWORD"; then
  create_database_sql="CREATE DATABASE $(sql_identifier "$PG_DATABASE") OWNER $(sql_identifier "$PG_USER") ENCODING 'UTF8';"
  "$PG_BIN/psql" -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d postgres -c \
    "$create_database_sql" >/dev/null 2>&1 || true
  if psql_connects "$PG_DATABASE" "$PG_PASSWORD"; then
    echo "  [db] $PG_DATABASE 数据库已就绪"
  else
    echo "  [error] 无法创建或连接 PostgreSQL 数据库 $PG_DATABASE"
    exit 1
  fi
else
  echo "  [db] $PG_DATABASE 数据库已存在"
fi

echo "=== [2/3] Redis @ 127.0.0.1:6379 ==="
if LANG=C LC_ALL=C "$REDIS_BIN/redis-cli" -h 127.0.0.1 -p 6379 ping >/dev/null 2>&1; then
  echo "  [skip] 已在运行"
else
  LANG=C LC_ALL=C "$REDIS_BIN/redis-server" --daemonize yes --port 6379 --dir /tmp --logfile /tmp/redis.log
  sleep 1
  if LANG=C LC_ALL=C "$REDIS_BIN/redis-cli" -h 127.0.0.1 -p 6379 ping >/dev/null 2>&1; then
    echo "  [start] 已启动"
  else
    echo "  [error] 启动失败，检查 /tmp/redis.log"
    exit 1
  fi
fi

echo "=== [3/3] MySQL @ 127.0.0.1:3306 ==="
if nc -z 127.0.0.1 3306 >/dev/null 2>&1; then
  echo "  [ok] 已在运行（通常作为 launchd 服务由系统管理）"
else
  echo "  [warn] MySQL 未响应 127.0.0.1:3306"
  echo "         请手动启动：sudo /usr/local/mysql/support-files/mysql.server start"
fi

echo ""
echo "=== 状态汇总 ==="
printf "  Postgres 5432  : %s\n" \
  "$("$PG_BIN/pg_isready" -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" 2>/dev/null | grep -oE 'accepting|no' || echo unreachable)"
printf "  Redis    6379  : %s\n" \
  "$(LANG=C LC_ALL=C "$REDIS_BIN/redis-cli" -h 127.0.0.1 -p 6379 ping 2>/dev/null || echo unreachable)"
printf "  MySQL    3306  : %s\n" \
  "$(nc -z 127.0.0.1 3306 2>/dev/null && echo LISTENING || echo unreachable)"
echo ""
echo "OK. 您现在可以："
echo "  1) 跑 LLM API 评测：make test-llm-api-suite   (需先在 .env 填 INSIGHTSQL_API_KEY)"
echo "  2) 启前后端调试    ：make start-local-stack"
echo "  3) 健康检查         ：curl http://127.0.0.1:8000/health"
