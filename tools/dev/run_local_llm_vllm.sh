#!/usr/bin/env bash
# 覆盖本地 vLLM OpenAI-compatible 服务启动入口，用于 InsightSQL LLM 探测。
set -euo pipefail

MODEL_ID="${1:-Qwen/Qwen2.5-Coder-7B-Instruct}"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8001}"
API_KEY="${API_KEY:-}"
GPU_MEMORY_UTILIZATION="${GPU_MEMORY_UTILIZATION:-0.90}"
MAX_MODEL_LEN="${MAX_MODEL_LEN:-8192}"
SERVED_MODEL_NAME="${SERVED_MODEL_NAME:-xiyan_sql_qwencoder_7b}"

echo "Starting vLLM OpenAI-compatible server"
echo "MODEL_ID=${MODEL_ID}"
echo "SERVED_MODEL_NAME=${SERVED_MODEL_NAME}"
echo "HOST=${HOST}"
echo "PORT=${PORT}"

args=(
  serve "${MODEL_ID}"
  --host "${HOST}"
  --port "${PORT}"
  --served-model-name "${SERVED_MODEL_NAME}"
  --gpu-memory-utilization "${GPU_MEMORY_UTILIZATION}"
  --max-model-len "${MAX_MODEL_LEN}"
)

if [[ -n "${API_KEY}" ]]; then
  args+=(--api-key "${API_KEY}")
fi

exec vllm "${args[@]}"
