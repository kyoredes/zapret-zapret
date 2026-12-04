"""Select the upstream Monkey DLL before pydivert opens any handles."""

from __future__ import annotations

import argparse
import hashlib
import struct
from pathlib import Path


ASSET_HASHES = {
    "WinDivert.dll": "944368b7a6eb0a97701e152a9171267db66377cc31bde415ab5da22c7a09cc43",
    "Monkey64.sys": "8da085332782708d8767bcace5327a6ec7283c17cfb85e40b03cd2323a90ddc2",
}
SETTING = ".windivert-hide"


def project_root() -> Path:
    here = Path(__file__).resolve().parent
    # Portable releases keep application modules in bin/ next to python/.
    return here.parent if (here / "python" / "python.exe").is_file() else here


def validate_assets(root: Path) -> Path:
    folder = root / "windivert-hide"
    for name, expected in ASSET_HASHES.items():
        path = folder / name
        if not path.is_file():
            raise ValueError(f"WinDivert Hide: missing {path}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"WinDivert Hide: SHA256 mismatch for {path}")
    return folder / "WinDivert.dll"


def set_enabled(root: Path, enabled: bool) -> None:
    marker = root / SETTING
    if enabled:
        validate_assets(root)
        marker.write_text("Monkey\n", encoding="ascii")
    else:
        marker.unlink(missing_ok=True)


def configure(enabled: bool | None = None, root: Path | None = None) -> bool:
    """Initialize once, on the main thread; never patch installed pydivert files."""
    root = root if root is not None else project_root()
    if enabled is None:
        enabled = (root / SETTING).is_file()
    if not enabled:
        return False
    if struct.calcsize("P") != 8:
        raise ValueError("WinDivert Hide requires 64-bit Python and Windows x64")
    dll_path = validate_assets(root)
    from pydivert import windivert_dll

    windivert_dll.DLL_PATH = str(dll_path)
    windivert_dll._init()
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure WinDivert Hide for every launcher")
    parser.add_argument("action", choices=("enable", "disable", "status"))
    args = parser.parse_args()
    root = project_root()
    try:
        if args.action != "status":
            set_enabled(root, args.action == "enable")
        enabled = (root / SETTING).is_file()
        print(f"WinDivert Hide: {'ON (Monkey)' if enabled else 'OFF (WinDivert)'}")
        if args.action != "disable":
            validate_assets(root)
            print("Upstream DLL/driver SHA256: OK")
        if args.action != "status":
            print("Restart zapret-zapret to apply. Close other WinDivert programs before switching.")
    except (OSError, ValueError) as exc:
        print(f"[ERROR] {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
