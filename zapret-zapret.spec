# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec building console and windowless executables sharing one runtime folder."""

from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = collect_all("pydivert")

a_console = Analysis(
    ["blocker.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["parsers"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz_console = PYZ(a_console.pure)

exe_console = EXE(
    pyz_console,
    a_console.scripts,
    [],
    exclude_binaries=True,
    name="zapret-zapret",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

exe_bg = EXE(
    pyz_console,
    a_console.scripts,
    [],
    exclude_binaries=True,
    name="zapret-zapret-bg",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe_console,
    exe_bg,
    a_console.binaries,
    a_console.datas,
    strip=False,
    upx=False,
    name="zapret-zapret",
)
