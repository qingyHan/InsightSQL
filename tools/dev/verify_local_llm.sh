#!/usr/bin/env bash
# 验证本地 LLM 状态和完整本地模型查询探测链路。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
API_DIR="$ROOT/apps/api"
PYTHON="${PYTHON:-$API_DIR/.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
  PYTHON="${PYTHON:-python3}"
fi

echo "[1/2] 检查本地模型服务状态..."
(cd "$API_DIR" && "$PYTHON" scripts/check_local_llm.py --backend local_api)

echo ""
echo "[2/2] 运行本地模型全链探针..."
(cd "$API_DIR" && "$PYTHON" scripts/probe_local_full_query.py --backend local_api)
