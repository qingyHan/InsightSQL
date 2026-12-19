# 验证本地 LLM 状态和完整本地模型查询探测链路。
Write-Host "[1/2] 检查本地模型服务状态..."
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$apiDir = Join-Path $root 'apps/api'
python (Join-Path $apiDir 'scripts/check_local_llm.py') --backend local_api
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "[2/2] 运行本地模型全链探针..."
python (Join-Path $apiDir 'scripts/probe_local_full_query.py') --backend local_api
exit $LASTEXITCODE
