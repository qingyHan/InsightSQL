# 覆盖后端临时测试目录清理入口，删除 pytest 缓存和临时目录。
param(
    [string]$BackendRoot = "apps/api",
    [switch]$KeepBytecode
)

$ErrorActionPreference = "Continue"
$resolvedBackendRoot = (Resolve-Path -LiteralPath $BackendRoot -ErrorAction Stop).Path

$targets = @(
    (Join-Path $resolvedBackendRoot ".pytest_cache"),
    (Join-Path $resolvedBackendRoot ".pytest_tmp")
)

$targets += Get-ChildItem $resolvedBackendRoot -Directory -Filter "pytest-cache-files-*" -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty FullName
if (-not $KeepBytecode) {
    foreach ($sourceDirectory in @("app", "scripts", "tests")) {
        $sourceRoot = Join-Path $resolvedBackendRoot $sourceDirectory
        if (Test-Path -LiteralPath $sourceRoot) {
            $targets += Get-ChildItem $sourceRoot -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
                Select-Object -ExpandProperty FullName
        }
    }
}

$removedCount = 0
foreach ($target in $targets) {
    if (-not (Test-Path $target)) {
        continue
    }
    try {
        $resolvedTarget = (Resolve-Path -LiteralPath $target -ErrorAction Stop).Path
        if (-not $resolvedTarget.StartsWith(
            $resolvedBackendRoot + [System.IO.Path]::DirectorySeparatorChar,
            [System.StringComparison]::OrdinalIgnoreCase
        )) {
            throw "Refusing to remove path outside backend root: $resolvedTarget"
        }
        Remove-Item -LiteralPath $resolvedTarget -Recurse -Force -ErrorAction Stop
        $removedCount += 1
    } catch {
        Write-Warning "Failed to remove $target : $($_.Exception.Message)"
    }
}

Write-Host "Removed backend cache directories: $removedCount"
exit 0
