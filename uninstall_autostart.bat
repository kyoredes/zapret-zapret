@echo off
chcp 65001 >nul
cd /d "%~dp0"

net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

schtasks /Delete /F /TN "zapret-zapret" >nul 2>&1
call "%~dp0stop.bat"
echo [OK] Autostart task "zapret-zapret" removed.
pause
