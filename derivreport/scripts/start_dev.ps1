# ============================================================
# DerivReport 本地开发环境一键启动
#   1) 检查 Docker（需先启动 Docker Desktop）
#   2) 启动 redis + mongo 容器
#   3) 后台启动 API（8000）与 worker
#   前端由 API 在同端口提供：http://127.0.0.1:8000/
# ============================================================

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

Write-Host "==> 检查 Docker..." -ForegroundColor Cyan
try {
    docker version --format "{{.Server.Version}}" | Out-Null
} catch {
    Write-Host "Docker 未运行，请先启动 Docker Desktop，再重新运行本脚本。" -ForegroundColor Red
    exit 1
}

Write-Host "==> 启动 redis / mongo ..." -ForegroundColor Cyan
docker compose up -d redis mongo mongo-init | Out-Null

Write-Host "==> 等待容器 healthy ..." -ForegroundColor Cyan
for ($i = 0; $i -lt 40; $i++) {
    $healthy = @(docker ps --format "{{.Names}} {{.Status}}" | Select-String "healthy")
    if ($healthy.Count -ge 2) { break }
    Start-Sleep -Seconds 2
}

$root = (Get-Location).Path

Write-Host "==> 启动 API (127.0.0.1:8000) ..." -ForegroundColor Cyan
Start-Process -FilePath "$root\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $root `
    -WindowStyle Hidden

Write-Host "==> 启动 worker ..." -ForegroundColor Cyan
Start-Process -FilePath "$root\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "worker.main" `
    -WorkingDirectory $root `
    -WindowStyle Hidden

# 轮询等待 API 就绪（最多 20 秒）
$apiOk = $false
$h = ""
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Seconds 1
    try {
        $h = (Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/health" -UseBasicParsing -TimeoutSec 2).Content
        $apiOk = $true
        break
    } catch { }
}

Write-Host ""
if ($apiOk) {
    Write-Host "启动完成：$h" -ForegroundColor Green
    Write-Host "前端地址：http://127.0.0.1:8000/" -ForegroundColor Green
} else {
    Write-Host "API 启动失败，请检查 .venv 与端口 8000 是否可用。" -ForegroundColor Yellow
}
