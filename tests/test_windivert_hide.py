"""Selection and integrity tests; no driver installation or admin rights needed."""

import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import windivert_hide as hide


class TestWinDivertHide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Windows TEMP can use an 8.3 alias (RUNNER~1); project_root resolves it.
        self.root = Path(self.tmp.name).resolve()
        shutil.copytree(hide.project_root() / "windivert-hide", self.root / "windivert-hide")

    def test_bundled_assets_are_exact_upstream_files(self):
        dll = hide.validate_assets(self.root)
        self.assertEqual(dll.name, "WinDivert.dll")
        for name in hide.ASSET_HASHES:
            data = (dll.parent / name).read_bytes()
            self.assertEqual(data[:2], b"MZ")
            pe = int.from_bytes(data[60:64], "little")
            self.assertEqual(data[pe:pe + 6], b"PE\0\0\x64\x86")  # AMD64

    def test_saved_setting_and_explicit_override(self):
        self.assertFalse(hide.configure(root=self.root))
        hide.set_enabled(self.root, True)
        dll = types.SimpleNamespace(DLL_PATH="stock.dll", _init=Mock())
        package = types.ModuleType("pydivert")
        package.windivert_dll = dll
        with patch.dict(sys.modules, {"pydivert": package}):
            self.assertFalse(hide.configure(False, self.root))
            dll._init.assert_not_called()
            self.assertEqual(dll.DLL_PATH, "stock.dll")
            self.assertTrue(hide.configure(root=self.root))
        dll._init.assert_called_once_with()
        self.assertEqual(Path(dll.DLL_PATH), self.root / "windivert-hide" / "WinDivert.dll")
        hide.set_enabled(self.root, False)
        self.assertFalse(hide.configure(root=self.root))

    def test_missing_and_modified_assets_fail_before_enabling(self):
        for name in hide.ASSET_HASHES:
            with self.subTest(name=name):
                path = self.root / "windivert-hide" / name
                original = path.read_bytes()
                path.write_bytes(original + b"modified")
                with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                    hide.set_enabled(self.root, True)
                self.assertFalse((self.root / hide.SETTING).exists())
                path.unlink()
                with self.assertRaisesRegex(ValueError, "missing"):
                    hide.set_enabled(self.root, True)
                path.write_bytes(original)

    def test_saved_mode_fails_closed_when_assets_are_corrupted(self):
        hide.set_enabled(self.root, True)
        (self.root / "windivert-hide" / "WinDivert.dll").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
            hide.configure(root=self.root)
        # A broken installation can still return to the stock driver.
        hide.set_enabled(self.root, False)
        self.assertFalse(hide.configure(root=self.root))

    def test_hide_rejects_32_bit_python(self):
        with patch.object(hide.struct, "calcsize", return_value=4):
            with self.assertRaisesRegex(ValueError, "64-bit"):
                hide.configure(True, self.root)

    def test_release_root_does_not_depend_on_working_directory(self):
        bin_dir = self.root / "bin"
        (bin_dir / "python").mkdir(parents=True)
        (bin_dir / "python" / "python.exe").touch()
        with patch.object(hide, "__file__", str(bin_dir / "windivert_hide.py")):
            self.assertEqual(hide.project_root(), self.root)


if __name__ == "__main__":
    unittest.main()
