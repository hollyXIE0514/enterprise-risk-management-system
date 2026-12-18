@echo off
setlocal
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "SIM_PY=python"
if exist "runtime\verify\venv\Scripts\python.exe" set "SIM_PY=runtime\verify\venv\Scripts\python.exe"
if exist ".venv\Scripts\python.exe" set "SIM_PY=.venv\Scripts\python.exe"
"%SIM_PY%" -B -X utf8 run_simulation.py %*
set "SIM_RC=%errorlevel%"
popd
set "SIM_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="--no-pause" set "SIM_PAUSE="
if defined SIM_PAUSE pause
exit /b %SIM_RC%
