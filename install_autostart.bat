@echo off
chcp 65001 >nul
cd /d "%~dp0"

net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

where uv >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Installing uv...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)

uv sync
if %errorlevel% neq 0 (
    echo [ERROR] uv sync failed.
    pause
    exit /b 1
)

set "PYTHONW=%~dp0.venv\Scripts\pythonw.exe"
set "SCRIPT=%~dp0blocker.py"
set "LOGFILE=%~dp0blocker.log"
set "PIDFILE=%~dp0blocker.pid"

schtasks /Create /F /TN "zapret-zapret" /SC ONLOGON /RL HIGHEST /TR "\"%PYTHONW%\" \"%SCRIPT%\" --log-file \"%LOGFILE%\" --pid-file \"%PIDFILE%\""
if %errorlevel% neq 0 (
    echo [ERROR] Failed to create scheduled task.
    pause
    exit /b 1
)

schtasks /Run /TN "zapret-zapret" >nul 2>&1
echo [OK] Autostart task "zapret-zapret" installed and started in background.
echo Logs: %LOGFILE%
pause
