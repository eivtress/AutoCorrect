"""Oppdateringen uten nett: nedlasting byttes ut med lokale filer. Kjør:  python -m unittest discover -s tests"""
import hashlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from autokorrektur import updater  # noqa: E402


def make_zip(version: str, top: str | None = None, evil: bool = False) -> bytes:
    top = top or f"app-{version}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{top}/autokorrektur/__init__.py", f'__version__ = "{version}"\n')
        zf.writestr(f"{top}/data/lexicon.tsv", "# test\n")
        if evil:
            zf.writestr("../../utenfor.txt", "skal ikke skrives")
    return buf.getvalue()


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "AutoKorrektur"
        (self.root / "app-3.1.0").mkdir(parents=True)
        (self.root / "current.txt").write_text("app-3.1.0", encoding="utf-8")
        self._old = updater.INSTALL_ROOT, updater._get
        updater.INSTALL_ROOT = self.root

    def tearDown(self):
        updater.INSTALL_ROOT, updater._get = self._old
        self.tmp.cleanup()

    def serve(self, files: dict):
        updater._get = lambda url, limit, timeout=20: files[url]

    def test_versions(self):
        self.assertGreater(updater.parse_version("3.10.0"), updater.parse_version("3.9.9"))
        self.assertGreater(updater.parse_version("v3.1.1"), updater.parse_version("3.1.0"))

    def test_install_ok(self):
        data = make_zip("3.1.1")
        self.serve({"https://x/app.zip": data})
        m = {"version": "3.1.1", "app_zip": "https://x/app.zip", "sha256": hashlib.sha256(data).hexdigest()}
        name = updater.install(m)
        self.assertEqual(name, "app-3.1.1")
        self.assertEqual((self.root / "current.txt").read_text(encoding="utf-8"), "app-3.1.1")
        self.assertTrue((self.root / "app-3.1.1" / "autokorrektur" / "__init__.py").exists())
        self.assertFalse(list(self.root.glob("*.partial")))

    def test_wrong_checksum_keeps_old_version(self):
        self.serve({"https://x/app.zip": make_zip("3.1.1")})
        m = {"version": "3.1.1", "app_zip": "https://x/app.zip", "sha256": "00" * 32}
        with self.assertRaises(ValueError):
            updater.install(m)
        self.assertEqual((self.root / "current.txt").read_text(encoding="utf-8"), "app-3.1.0")

    def test_zip_slip_rejected(self):
        data = make_zip("3.1.1", evil=True)
        self.serve({"https://x/app.zip": data})
        m = {"version": "3.1.1", "app_zip": "https://x/app.zip", "sha256": hashlib.sha256(data).hexdigest()}
        with self.assertRaises(ValueError):
            updater.install(m)
        self.assertFalse((Path(self.tmp.name).parent / "utenfor.txt").exists())
        self.assertEqual((self.root / "current.txt").read_text(encoding="utf-8"), "app-3.1.0")

    def test_wrong_version_inside_zip_rejected(self):
        data = make_zip("3.0.0", top="app-3.1.1")
        self.serve({"https://x/app.zip": data})
        m = {"version": "3.1.1", "app_zip": "https://x/app.zip", "sha256": hashlib.sha256(data).hexdigest()}
        with self.assertRaises(ValueError):
            updater.install(m)

    def test_only_https(self):
        updater._get = self._old[1]
        with self.assertRaises(ValueError):
            updater._get("http://eksempel.no/update.json", 100)

    def test_cleanup_keeps_current(self):
        (self.root / "app-3.0.0").mkdir()
        (self.root / "app-3.1.1").mkdir()
        (self.root / "current.txt").write_text("app-3.1.1", encoding="utf-8")
        updater.cleanup_old_versions()
        self.assertFalse((self.root / "app-3.0.0").exists())
        self.assertTrue((self.root / "app-3.1.1").exists())


if __name__ == "__main__":
    unittest.main()
