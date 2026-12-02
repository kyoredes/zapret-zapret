@echo off
chcp 65001 >nul
cd /d "%~dp0"

net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

set "BLOCKLIST=%~dp0blocklist.txt"
set "LOGFILE=%~dp0blocker.log"
set "PIDFILE=%~dp0blocker.pid"

:: Standalone release bundle (signed Python Embeddable)
if exist "%~dp0bin\python\pythonw.exe" (
    set "TASK_CMD=\"%~dp0bin\python\pythonw.exe\" \"%~dp0bin\blocker.py\" --blocklist \"%BLOCKLIST%\" --log-file \"%LOGFILE%\" --pid-file \"%PIDFILE%\""
    goto :register
)

:: Source mode via uv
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

set "TASK_CMD=\"%~dp0.venv\Scripts\pythonw.exe\" \"%~dp0blocker.py\" --blocklist \"%BLOCKLIST%\" --log-file \"%LOGFILE%\" --pid-file \"%PIDFILE%\""

:register
schtasks /Create /F /TN "zapret-zapret" /SC ONLOGON /RL HIGHEST /TR "%TASK_CMD%"
if %errorlevel% neq 0 (
    echo [ERROR] Failed to create scheduled task.
    pause
    exit /b 1
)

schtasks /Run /TN "zapret-zapret" >nul 2>&1
echo [OK] Autostart task "zapret-zapret" installed and started in background.
echo Logs: %LOGFILE%
pause
