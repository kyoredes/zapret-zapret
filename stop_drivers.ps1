# Only unload drivers whose exact file path belongs to this copy of the app.
# In particular, never stop the driver of a neighbouring zapret installation.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$ownedPaths = @(
    (Join-Path $root 'windivert-hide\Monkey64.sys')
    (Join-Path $root '.venv\Lib\site-packages\pydivert\windivert_dll\WinDivert64.sys')
    (Join-Path $root '.venv\Lib\site-packages\pydivert\windivert_dll\WinDivert32.sys')
    (Join-Path $root 'bin\python\Lib\site-packages\pydivert\windivert_dll\WinDivert64.sys')
    (Join-Path $root 'bin\python\Lib\site-packages\pydivert\windivert_dll\WinDivert32.sys')
)
try {
    $drivers = Get-CimInstance Win32_SystemDriver | Where-Object {
        $_.Name -match '^(WinDivert(?:\d+\.\d+)?|Monkey)$'
    }
    foreach ($driver in $drivers) {
        $path = $driver.PathName.Trim('"') -replace '^\\\?\?\\', ''
        if ($path -notin $ownedPaths) { continue }
        & sc.exe stop $driver.Name | Out-Host
        $stopResult = $LASTEXITCODE
        # 1062: already stopped; a failed stop must never be reported as success.
        if ($stopResult -notin @(0, 1062)) {
            throw "Cannot stop $($driver.Name) (sc.exe exit $stopResult). Close programs using WinDivert and retry."
        }
        & sc.exe delete $driver.Name | Out-Host
        if ($LASTEXITCODE -notin @(0, 1060, 1072)) {
            throw "Cannot delete driver service $($driver.Name)."
        }
    }
} catch {
    Write-Host "[ERROR] $_"
    exit 1
}
