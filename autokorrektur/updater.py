"""
updater.py - ser etter og installerer nye versjoner via internett.

Hvor: autokorrektur/update_source.json -> {"manifest_url": "https://github.com/<eier>/<repo>/releases/latest/download/update.json"}
      (skrives av tools/package.py --repo eier/repo). Mangler filen, er oppdatering slått av (utviklerversjon).

update.json (lages av tools/package.py og lastes opp som vedlegg til en GitHub-release):
  {"version": "3.1.1", "app_zip": "<url>", "sha256": "<hex>", "runtime": "3.14.5", "full_zip": "<url>", "notes": "..."}

Trygghet:
  - bare HTTPS, og zip-filen må ha nøyaktig SHA-256-summen fra update.json
  - zip-filen kan ikke skrive utenfor sin egen mappe
  - hver versjon får sin egen mappe (app-3.1.1). current.txt peker på den aktive. Går noe galt,
    fortsetter den gamle versjonen som før.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import __version__
from .settings import INSTALL_ROOT

SOURCE_FILE = Path(__file__).resolve().parent / "update_source.json"
USER_AGENT = f"AutoKorrektur-updater/{__version__}"
MAX_DOWNLOAD = 150 * 1024 * 1024


def parse_version(v: str) -> tuple[int, ...]:
    out = []
    for part in v.strip().lstrip("v").split("."):
        digits = "".join(c for c in part if c.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def manifest_url() -> str | None:
    try:
        url = json.loads(SOURCE_FILE.read_text(encoding="utf-8")).get("manifest_url", "")
    except (OSError, ValueError):
        return None
    return url if url.startswith("https://") else None


def available() -> bool:
    """Kan denne kopien oppdatere seg selv? (installert/pakket versjon med kjent kilde)"""
    return bool(INSTALL_ROOT and (INSTALL_ROOT / "current.txt").exists() and manifest_url())


def _get(url: str, limit: int, timeout: float = 20.0) -> bytes:
    if not url.startswith("https://"):
        raise ValueError("bare https er tillatt")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("filen er for stor")
    return data


def check() -> dict | None:
    """Returnerer manifestet hvis det finnes en nyere versjon, ellers None."""
    url = manifest_url()
    if not url:
        return None
    m = json.loads(_get(url, 1024 * 1024).decode("utf-8"))
    if parse_version(m["version"]) > parse_version(__version__):
        return m
    return None


def runtime_ok(m: dict) -> bool:
    """Den nye versjonen kan installeres som en vanlig oppdatering hvis Python-versjonen er den samme."""
    return m.get("runtime", platform.python_version()) == platform.python_version()


def _safe_extract(zf: zipfile.ZipFile, dest: Path) -> None:
    root = dest.resolve()
    for info in zf.infolist():
        target = (dest / info.filename).resolve()
        if not (target == root or root in target.parents):
            raise ValueError(f"ugyldig filsti i zip: {info.filename}")
    zf.extractall(dest)


def install(m: dict, progress=None) -> str:
    """Laster ned, sjekker og pakker ut den nye versjonen. Returnerer mappenavnet (app-x.y.z).
    current.txt oppdateres til slutt, så en avbrutt oppdatering aldri ødelegger den gamle."""
    if not INSTALL_ROOT:
        raise RuntimeError("ikke en installert versjon")
    version = m["version"]
    name = f"app-{version}"
    if not all(c.isalnum() or c in ".-" for c in version):
        raise ValueError("ugyldig versjonsnummer")
    (progress or (lambda s: None))("Laster ned ...")
    data = _get(m["app_zip"], MAX_DOWNLOAD, timeout=120)
    digest = hashlib.sha256(data).hexdigest()
    if digest.lower() != str(m["sha256"]).lower():
        raise ValueError("sjekksummen stemmer ikke; oppdateringen er ikke installert")
    (progress or (lambda s: None))("Pakker ut ...")
    partial = INSTALL_ROOT / f"{name}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as td:
        zpath = Path(td) / "update.zip"
        zpath.write_bytes(data)
        with zipfile.ZipFile(zpath) as zf:
            _safe_extract(zf, partial)
    # zip-filen har én toppmappe (app-x.y.z); flytt innholdet opp
    inner = partial / name
    src = inner if inner.is_dir() else partial
    init = src / "autokorrektur" / "__init__.py"
    if not init.exists() or f'"{version}"' not in init.read_text(encoding="utf-8"):
        shutil.rmtree(partial, ignore_errors=True)
        raise ValueError("pakken inneholder ikke riktig versjon")
    final = INSTALL_ROOT / name
    shutil.rmtree(final, ignore_errors=True)
    os.replace(src, final)
    shutil.rmtree(partial, ignore_errors=True)
    tmp = INSTALL_ROOT / "current.txt.tmp"
    tmp.write_text(name, encoding="utf-8")
    os.replace(tmp, INSTALL_ROOT / "current.txt")
    return name


def cleanup_old_versions() -> None:
    """Sletter gamle app-*-mapper (ikke den som er aktiv nå)."""
    if not INSTALL_ROOT:
        return
    try:
        current = (INSTALL_ROOT / "current.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return
    running = Path(__file__).resolve().parent.parent.name
    for d in INSTALL_ROOT.glob("app-*"):
        if d.is_dir() and d.name not in (current, running):
            shutil.rmtree(d, ignore_errors=True)
