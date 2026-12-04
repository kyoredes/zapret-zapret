@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

:: Auto-elevate to Administrator (required by WinDivert and Task Scheduler)
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting Administrator privileges...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

:menu
cls
echo ==================================================
echo              zapret-zapret  service
echo ==================================================
set "RULES_COUNT=0"
if exist "%~dp0blocklist.txt" (
    for /f "usebackq delims=" %%C in (`powershell -NoProfile -Command "$l = Get-Content '%~dp0blocklist.txt' | ForEach-Object { ($_ -split '#')[0].Trim() } | Where-Object { $_ }; @($l).Count"`) do set "RULES_COUNT=%%C"
)
if "!RULES_COUNT!"=="0" (
    echo.
    echo [WARN] blocklist.txt пустой ^(0 активных правил^) — ничего не блокируется!
    echo        Добавьте домены/IP через пункт 7.
)
echo.
echo   1. Запустить (с окном консоли)
echo   2. Запустить в фоне (без окна)
echo   3. Запустить наблюдение (--log-all)
echo   4. Остановить фоновый процесс
echo   ----------------------------------------------
echo   5. Установить автозапуск (фоновый)
echo   6. Удалить автозапуск и остановить
echo   ----------------------------------------------
echo   7. Открыть blocklist.txt
echo   8. Показать лог (blocker.log)
echo   9. Диагностика
echo  10. Запустить тесты / проверку сборки
if exist "%~dp0.windivert-hide" (
    echo  11. WinDivert Hide: ВКЛ ^(Monkey^) — выключить
) else (
    echo  11. WinDivert Hide: ВЫКЛ — включить
)
echo   0. Выход
echo.
set "choice="
set /p "choice=Выберите пункт [0-11]: "

if "%choice%"=="1" goto :run_console
if "%choice%"=="2" goto :run_bg
if "%choice%"=="3" goto :run_observe
if "%choice%"=="4" goto :stop_bg
if "%choice%"=="5" goto :install_auto
if "%choice%"=="6" goto :uninstall_auto
if "%choice%"=="7" goto :edit_blocklist
if "%choice%"=="8" goto :show_log
if "%choice%"=="9" goto :diagnostics
if "%choice%"=="10" goto :run_tests
if "%choice%"=="11" goto :toggle_hide
if "%choice%"=="0" exit /b 0
goto :menu

:run_console
cls
if exist "%~dp0bin\python\python.exe" (
    "%~dp0bin\python\python.exe" "%~dp0bin\blocker.py" --blocklist "%~dp0blocklist.txt"
) else (
    uv run blocker.py --blocklist "%~dp0blocklist.txt"
)
echo.
pause
goto :menu

:run_bg
cls
call "%~dp0start_background.bat"
goto :menu

:run_observe
cls
if exist "%~dp0bin\python\python.exe" (
    "%~dp0bin\python\python.exe" "%~dp0bin\blocker.py" --blocklist "%~dp0blocklist.txt" --log-all
) else (
    uv run blocker.py --blocklist "%~dp0blocklist.txt" --log-all
)
echo.
pause
goto :menu

:stop_bg
cls
call "%~dp0stop.bat"
goto :menu

:install_auto
cls
call "%~dp0install_autostart.bat"
goto :menu

:uninstall_auto
cls
call "%~dp0uninstall_autostart.bat"
goto :menu

:edit_blocklist
if not exist "%~dp0blocklist.txt" type nul > "%~dp0blocklist.txt"
start "" notepad "%~dp0blocklist.txt"
goto :menu

:show_log
cls
echo === Последние 40 строк blocker.log ===
echo.
if exist "%~dp0blocker.log" (
    powershell -NoProfile -Command "Get-Content -Encoding UTF8 -Tail 40 '%~dp0blocker.log'"
) else (
    echo Файл blocker.log пока не создан.
)
echo.
pause
goto :menu

:diagnostics
cls
echo === Диагностика zapret-zapret ===
echo.
call :hide_command status
echo.
if exist "%~dp0bin\python\python.exe" (
    echo [Режим]       Готовый релиз ^(signed Python Embeddable^)
) else (
    echo [Режим]       Исходники ^(uv^)
    where uv >nul 2>&1 && (echo [uv]          Установлен) || (echo [uv]          НЕ найден)
)

echo.
echo [Процесс]
powershell -NoProfile -Command "$p = Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^pythonw?\.exe$' -and $_.CommandLine -like '*blocker.py*' }; if ($p) { $p | Select-Object ProcessId, Name, CreationDate | Format-Table -AutoSize } else { '  Не запущен' }"

echo [Автозапуск]
schtasks /Query /TN "zapret-zapret" >nul 2>&1 && (echo   Задача "zapret-zapret" установлена) || (echo   Не установлен)

echo.
echo [Blocklist]
if exist "%~dp0blocklist.txt" (
    powershell -NoProfile -Command "$lines = @(Get-Content '%~dp0blocklist.txt' | ForEach-Object { ($_ -split '#')[0].Trim() } | Where-Object { $_ }); if ($lines.Count -eq 0) { '  [WARN] Активных правил: 0 (блоклист пустой, ничего не блокируется!)' } else { '  Активных правил: ' + $lines.Count }"
) else (
    echo   [WARN] Файл blocklist.txt не найден!
)

echo.
echo [Соседние сервисы]
powershell -NoProfile -Command "if (Get-Process -Name winws -ErrorAction SilentlyContinue) { '  zapret (winws.exe): запущен (приоритет ниже, конфликта нет)' } else { '  zapret (winws.exe): не запущен' }; if (Get-NetTCPConnection -LocalPort 3067 -State Listen -ErrorAction SilentlyContinue) { '  Локальный прокси :3067: активен (будет фильтроваться)' } else { '  Локальный прокси :3067: не активен' }"

echo.
pause
goto :menu

:toggle_hide
cls
set "HIDE_ACTION=enable"
if exist "%~dp0.windivert-hide" set "HIDE_ACTION=disable"
call :hide_command !HIDE_ACTION!
if errorlevel 1 (
    echo [ERROR] Не удалось изменить режим WinDivert Hide.
) else (
    call "%~dp0stop.bat"
    echo.
    echo Закройте другие программы с WinDivert перед сменой драйвера.
    echo Запустите блокировщик снова через пункт 1, 2 или 3.
)
pause
goto :menu

:hide_command
if exist "%~dp0bin\python\python.exe" (
    "%~dp0bin\python\python.exe" "%~dp0bin\windivert_hide.py" %1
) else (
    uv run python "%~dp0windivert_hide.py" %1
)
exit /b %errorlevel%

:run_tests
cls
echo === Запуск тестов ===
echo.
if exist "%~dp0tests\test_parsers.py" (
    where uv >nul 2>&1
    if !errorlevel! equ 0 (
        uv run python -m unittest discover -s tests -v
    ) else (
        echo [WARN] uv не найден — не удалось запустить unittest.
    )
) else if exist "%~dp0bin\python\python.exe" (
    echo Проверка портативного Python и модулей...
    "%~dp0bin\python\python.exe" -c "import pydivert, parsers, windivert_hide; windivert_hide.validate_assets(windivert_hide.project_root()); print('[OK] pydivert + parsers + WinDivert Hide loaded')"
    "%~dp0bin\python\python.exe" "%~dp0bin\blocker.py" --help >nul 2>&1
    if !errorlevel! equ 0 (
        echo [OK] bin\blocker.py запускается корректно.
    ) else (
        echo [ERROR] Ошибка запуска bin\blocker.py
    )
    if exist "%~dp0bin\python\pythonw.exe" (
        echo [OK] bin\python\pythonw.exe на месте.
    ) else (
        echo [ERROR] bin\python\pythonw.exe отсутствует.
    )
    if exist "%~dp0blocklist.txt" (
        echo [OK] blocklist.txt найден.
    ) else (
        echo [ERROR] blocklist.txt отсутствует.
    )
) else (
    echo Тесты не найдены.
)
echo.
pause
goto :menu
