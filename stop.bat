@echo off
chcp 65001 >nul
cd /d "%~dp0"

net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

if exist "%~dp0blocker.pid" (
    for /f "usebackq delims=" %%P in ("%~dp0blocker.pid") do (
        taskkill /F /PID %%P >nul 2>&1
    )
    del /f /q "%~dp0blocker.pid" >nul 2>&1
)

powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^pythonw?\.exe$' -and $_.CommandLine -like '*blocker.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

:: Unload only this installation's WinDivert/Monkey driver.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop_drivers.ps1"
if errorlevel 1 (
    echo [ERROR] Process stopped, but driver cleanup failed. See the error above.
    pause
    exit /b 1
)

echo [OK] zapret-zapret stopped.
timeout /t 2 >nul
