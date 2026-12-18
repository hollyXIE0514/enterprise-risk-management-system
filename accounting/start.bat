@echo off
cd /d %~dp0
if "%HAA_MODE%"=="" set HAA_MODE=standalone
if not exist server\haa.db (
  echo 首次启动：初始化数据库并灌入完整演示数据
  python -m server.app --reset --full-seed
) else (
  python -m server.app
)
