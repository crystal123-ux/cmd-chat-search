@echo off
setlocal
set PYTHONUTF8=1
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" "%~dp0bench.py" %*
) else (
    python "%~dp0bench.py" %*
)
exit /b %errorlevel%
