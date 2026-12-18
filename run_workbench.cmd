@echo off
setlocal
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "WB_PY=python"
if exist ".venv\Scripts\python.exe" set "WB_PY=.venv\Scripts\python.exe"
if exist "runtime\verify\venv\Scripts\python.exe" set "WB_PY=runtime\verify\venv\Scripts\python.exe"
"%WB_PY%" -B -X utf8 -u -m workbench.prepare
if errorlevel 1 goto failed
if /I "%~1"=="--prepare" goto done
set "WB_OPEN=--open"
if /I "%~1"=="--no-pause" set "WB_OPEN="
"%WB_PY%" -B -X utf8 -u -m workbench.start %WB_OPEN%
if errorlevel 1 goto failed
:done
popd
exit /b 0
:failed
echo See workbench\README.md and runtime\workbench\logs
popd
if /I not "%~1"=="--no-pause" if /I not "%~1"=="--prepare" pause
exit /b 1
