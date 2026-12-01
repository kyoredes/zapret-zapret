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

taskkill /F /IM zapret-zapret.exe >nul 2>&1
taskkill /F /IM zapret-zapret-bg.exe >nul 2>&1

powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^pythonw?\.exe$' -and $_.CommandLine -like '*blocker.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

:: Unload WinDivert driver only if it was loaded from this folder (never touch zapret-discord-youtube's driver)
powershell -NoProfile -Command "$dir = '%~dp0'.TrimEnd('\'); $drv = Get-CimInstance Win32_SystemDriver -Filter \"Name='WinDivert'\" -ErrorAction SilentlyContinue; if ($drv -and $drv.PathName -like \"*$dir*\") { sc.exe stop WinDivert | Out-Null; sc.exe delete WinDivert | Out-Null }"

echo [OK] zapret-zapret stopped.
timeout /t 2 >nul
