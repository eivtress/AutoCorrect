"""
package.py - lager pakken du deler med kolleger, og oppdateringsfilene.

  python tools/package.py --repo <github-bruker>/<repo>

Lager i dist/:
  AutoKorrektur-<versjon>.zip       hele programmet (til nye brukere): pakk ut, dobbeltklikk AutoKorrektur.exe
  AutoKorrektur-app-<versjon>.zip   bare appen (det oppdateringen laster ned, ~20 MB)
  update.json                       versjon + sjekksum; appen leser denne for å se om det finnes noe nytt

Last opp alle tre som vedlegg til en ny GitHub-release med tag v<versjon> (se PUBLISERING.md).
Krever build/cache/python-<versjon>-embed-amd64.zip (den offisielle innebygde Python fra python.org).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
DATA_FILES = ("lexicon.tsv", "bigrams_nb.bin", "bigrams_en.bin", "dict_nb.bin", "dict_en.bin", "KILDER.txt")

README = """AutoKorrektur {version}
=====================

Retter skrivefeil automatisk når du trykker mellomrom, i alle programmer (Word, Outlook, Teams,
nettleseren ...). Norsk og engelsk.

KOM I GANG
  1. Pakk ut hele mappen (høyreklikk zip-filen > Pakk ut alle).
  2. Dobbeltklikk AutoKorrektur.exe og svar Ja på spørsmålet om å installere.
     Den installeres for deg alene (ingen administratorrettigheter), starter når du logger på,
     og legger seg som et blått ikon ved klokken.
  Får du «Windows beskyttet PC-en»: klikk «Mer informasjon» > «Kjør likevel».

BRUK
  Pause-tasten               slå av/på
  Backspace rett etter       angre en rettelse
  Høyreklikk ikonet          ordlister, innstillinger, oppdateringer, avslutt

Slå av Windows' egen autokorrektur (Innstillinger > Tid og språk > Skriving), ellers retter to
programmer samtidig.

Programmet lagrer ikke det du skriver, og bruker bare internett for å se etter oppdateringer.
"""


def version() -> str:
    m = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "autokorrektur" / "__init__.py").read_text(encoding="utf-8"))
    return m.group(1)


def copy_app(dst: Path, repo: str | None) -> None:
    def ignore(_d, names):
        return [n for n in names if n == "__pycache__" or n.endswith(".pyc")]
    shutil.copytree(ROOT / "autokorrektur", dst / "autokorrektur", ignore=ignore)
    (dst / "data").mkdir(parents=True)
    for f in DATA_FILES:
        shutil.copy2(ROOT / "data" / f, dst / "data" / f)
    src = dst / "autokorrektur" / "update_source.json"
    if repo:
        src.write_text(json.dumps({"manifest_url": f"https://github.com/{repo}/releases/latest/download/update.json"},
                                  indent=2), encoding="utf-8")
    elif src.exists():
        src.unlink()


def build_launcher(out: Path, ver: str) -> None:
    cs = (ROOT / "launcher" / "AutoKorrektur.cs").read_text(encoding="utf-8")
    num = ".".join((ver.split(".") + ["0", "0", "0"])[:3]) + ".0"
    cs = re.sub(r'Assembly(File)?Version\("[^"]+"\)', lambda m: f'Assembly{m.group(1) or ""}Version("{num}")', cs)
    tmp = DIST / "AutoKorrektur.cs"
    tmp.write_text(cs, encoding="utf-8")
    cmd = [str(CSC), "/nologo", "/target:winexe", "/optimize+", "/platform:anycpu",
           f"/win32icon:{ROOT / 'autokorrektur' / 'assets' / 'icon_on.ico'}",
           "/reference:System.Windows.Forms.dll", f"/out:{out}", str(tmp)]
    subprocess.run(cmd, check=True)
    tmp.unlink()


def zip_dir(src: Path, zpath: Path, top: str) -> None:
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                zf.write(p, f"{top}/{p.relative_to(src).as_posix()}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", help="GitHub eier/repo der oppdateringene publiseres, f.eks. ola/autokorrektur")
    ap.add_argument("--notes", default="", help="Kort tekst om hva som er nytt (vises før oppdatering)")
    ap.add_argument("--skip-tests", action="store_true", help="Bygg uten å kjøre testene (bare for feilsøking)")
    a = ap.parse_args()

    if not a.skip_tests:
        print("Kjører testene før pakken bygges ...", flush=True)
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=ROOT)
        if r.returncode != 0:
            sys.exit("Testene feilet. Pakken er ikke bygget, så en ødelagt versjon kan ikke gis ut.")

    ver = version()
    py = platform.python_version()
    embed = ROOT / "build" / "cache" / f"python-{py}-embed-amd64.zip"
    if not embed.exists():
        sys.exit(f"Mangler {embed}. Last ned fra https://www.python.org/ftp/python/{py}/{embed.name}")

    shutil.rmtree(DIST, ignore_errors=True)
    pkg = DIST / "AutoKorrektur"
    (pkg / "runtime").mkdir(parents=True)
    with zipfile.ZipFile(embed) as zf:
        zf.extractall(pkg / "runtime")
    app_name = f"app-{ver}"
    copy_app(pkg / app_name, a.repo)
    (pkg / "current.txt").write_text(app_name, encoding="utf-8")
    (pkg / "LES MEG.txt").write_text(README.format(version=ver), encoding="utf-8-sig")
    build_launcher(pkg / "AutoKorrektur.exe", ver)

    full = DIST / f"AutoKorrektur-{ver}.zip"
    zip_dir(pkg, full, "AutoKorrektur")
    app_zip = DIST / f"AutoKorrektur-app-{ver}.zip"
    zip_dir(pkg / app_name, app_zip, app_name)
    digest = hashlib.sha256(app_zip.read_bytes()).hexdigest()
    base = f"https://github.com/{a.repo}/releases/download/v{ver}" if a.repo else "https://<sett --repo>"
    manifest = {"version": ver, "runtime": py, "sha256": digest, "notes": a.notes,
                "app_zip": f"{base}/{app_zip.name}", "full_zip": f"{base}/{full.name}"}
    (DIST / "update.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    mb = lambda p: f"{p.stat().st_size / 1e6:.1f} MB"
    print(f"AutoKorrektur {ver} (Python {py})")
    print(f"  {full.relative_to(ROOT)}   {mb(full)}   <- del denne med kolleger")
    print(f"  {app_zip.relative_to(ROOT)}   {mb(app_zip)}")
    print(f"  dist/update.json   sha256 {digest[:16]}...")
    if not a.repo:
        print("  OBS: uten --repo kan ikke appen se etter oppdateringer.")


if __name__ == "__main__":
    main()
