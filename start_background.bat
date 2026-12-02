@echo off
chcp 65001 >nul
cd /d "%~dp0"

:: Auto-elevate to Administrator (required by WinDivert), preserving arguments
net session >nul 2>&1
if %errorlevel% neq 0 (
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    ) else (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
    )
    exit /b
)

:: Stop previous background instance if running
if exist "%~dp0blocker.pid" (
    for /f "usebackq delims=" %%P in ("%~dp0blocker.pid") do taskkill /F /PID %%P >nul 2>&1
    del /f /q "%~dp0blocker.pid" >nul 2>&1
)

:: Standalone release bundle (signed Python Embeddable pythonw.exe, windowless)
if exist "%~dp0bin\python\pythonw.exe" (
    start "" /b "%~dp0bin\python\pythonw.exe" "%~dp0bin\blocker.py" --blocklist "%~dp0blocklist.txt" --log-file "%~dp0blocker.log" --pid-file "%~dp0blocker.pid" %*
    echo [OK] zapret-zapret started in background. Logs: blocker.log
    echo Use stop.bat to stop it.
    timeout /t 3 >nul
    exit /b 0
)

:: Source mode via uv
where uv >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Installing uv...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)

where uv >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Failed to find uv. Install it from https://docs.astral.sh/uv/
    pause
    exit /b 1
)

uv sync
if %errorlevel% neq 0 (
    echo [ERROR] uv sync failed.
    pause
    exit /b 1
)

set "PYTHONW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" (
    echo [ERROR] pythonw.exe not found at "%PYTHONW%".
    pause
    exit /b 1
)

start "" /b "%PYTHONW%" "%~dp0blocker.py" --blocklist "%~dp0blocklist.txt" --log-file "%~dp0blocker.log" --pid-file "%~dp0blocker.pid" %*
echo [OK] zapret-zapret started in background. Logs: blocker.log
echo Use stop.bat to stop it.
timeout /t 3 >nul
