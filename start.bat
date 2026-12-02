@echo off
chcp 65001 >nul
cd /d "%~dp0"

:: Auto-elevate to Administrator (required by WinDivert), preserving arguments
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting Administrator privileges...
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    ) else (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
    )
    exit /b
)

:: Standalone release bundle (signed Python Embeddable, no installation required)
if exist "%~dp0bin\python\python.exe" (
    echo Starting zapret-zapret...
    "%~dp0bin\python\python.exe" "%~dp0bin\blocker.py" --blocklist "%~dp0blocklist.txt" %*
    pause
    exit /b %errorlevel%
)

:: Source mode via uv
where uv >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] uv not found, installing uv...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)

where uv >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Failed to find uv. Install it manually from https://docs.astral.sh/uv/
    pause
    exit /b 1
)

echo Starting zapret-zapret via uv...
uv run blocker.py --blocklist "%~dp0blocklist.txt" %*
pause
