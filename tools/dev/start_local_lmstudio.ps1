# 覆盖本地 LM Studio 启动入口，按模型配置启动本地推理服务。
param(
    [string]$ModelKey = "",
    [string]$Identifier = "xiyan_sql_qwencoder_7b",
    [int]$Port = 8001,
    [string]$Gpu = "max",
    [int]$ContextLength = 8192
)

$lmsCommand = Get-Command lms -ErrorAction SilentlyContinue
if (-not $lmsCommand) {
    Write-Error "未找到 LM Studio CLI `lms`。请先安装 LM Studio，并在设置中启用 CLI。"
    exit 1
}

Write-Host "启动 LM Studio 本地 OpenAI-compatible 服务，端口: $Port"
lms server start --port $Port

if ($ModelKey) {
    Write-Host "尝试加载模型: $ModelKey -> $Identifier"
    lms load $ModelKey --identifier $Identifier --gpu $Gpu --context-length $ContextLength
} else {
    Write-Host "未传入 ModelKey，已只启动服务。"
    Write-Host "可后续执行: lms load <model_key> --identifier $Identifier --gpu $Gpu --context-length $ContextLength"
}

Write-Host ""
Write-Host "建议把 .env 中这些值改成："
Write-Host "INSIGHTSQL_LLM_BACKEND=local_api"
Write-Host "INSIGHTSQL_LOCAL_LLM_BASE_URL=http://127.0.0.1:$Port/v1"
Write-Host "INSIGHTSQL_LOCAL_LLM_MODEL=$Identifier"
Write-Host ""
Write-Host "随后执行："
Write-Host "make local-llm-check"
Write-Host "make local-llm-probe"
