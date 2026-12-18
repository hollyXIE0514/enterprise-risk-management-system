# ============================================================
# DerivReport 本地开发环境停止
#   停止 API / worker 进程；容器保留（如需停容器另行 docker compose down）
# ============================================================

$ErrorActionPreference = "SilentlyContinue"
Set-Location (Split-Path -Parent $PSScriptRoot)

Write-Host "==> 停止 API / worker ..." -ForegroundColor Cyan
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match "worker.main|uvicorn" } |
    ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host ("  已停止 PID " + $_.ProcessId)
    }

Write-Host "==> 完成。容器仍在运行（如需停止：docker compose down）" -ForegroundColor Green
