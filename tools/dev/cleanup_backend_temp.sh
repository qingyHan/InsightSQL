#!/usr/bin/env bash
# 覆盖后端临时测试目录清理入口，删除 pytest 缓存和临时目录。
set -uo pipefail

BACKEND_ROOT="${1:-apps/api}"

for target in "$BACKEND_ROOT/.pytest_cache" "$BACKEND_ROOT/.pytest_tmp"; do
  if [ -d "$target" ]; then
    rm -rf "$target" && echo "Removed: $target" || echo "Failed to remove: $target"
  fi
done

for dir in "$BACKEND_ROOT"/pytest-cache-files-*; do
  if [ -d "$dir" ]; then
    rm -rf "$dir" && echo "Removed: $dir" || echo "Failed to remove: $dir"
  fi
done
