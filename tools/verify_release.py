"""
verify_release.py - sjekker at en publisert utgivelse på GitHub er hel, slik kollegenes app vil se den.

  python tools/verify_release.py 3.2.0 [--repo eivtress/AutoCorrect]

Sjekker at:
  1. update.json bak «latest» oppgir denne versjonen,
  2. oppdateringszipen har nøyaktig sjekksummen i update.json og er under appens grense,
  3. den fulle pakken på GitHub er byte for byte lik dist/AutoKorrektur-<versjon>.zip.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from autokorrektur import updater  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("version")
    ap.add_argument("--repo", default="eivtress/AutoCorrect")
    a = ap.parse_args()
    ok = True

    def check(cond: bool, text: str) -> None:
        nonlocal ok
        ok &= cond
        print(f"{'OK  ' if cond else 'FEIL'} {text}")

    url = f"https://github.com/{a.repo}/releases/latest/download/update.json"
    m = json.loads(updater._get(url, 1024 * 1024).decode("utf-8"))
    check(m.get("version") == a.version, f"update.json oppgir versjon {m.get('version')} (ventet {a.version})")

    app = updater._get(m["app_zip"], updater.MAX_DOWNLOAD)
    check(hashlib.sha256(app).hexdigest() == m["sha256"], f"sjekksummen til oppdateringen stemmer ({len(app) / 1e6:.1f} MB)")

    local = ROOT / "dist" / f"AutoKorrektur-{a.version}.zip"
    full = updater._get(m["full_zip"], updater.MAX_DOWNLOAD)
    if local.exists():
        check(full == local.read_bytes(), f"den fulle pakken er lik {local.name} ({len(full) / 1e6:.1f} MB)")
    else:
        print(f"     (fant ikke {local.name} lokalt; hoppet over sammenligningen)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
