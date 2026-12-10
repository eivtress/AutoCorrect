"""
get_data.py - henter kildedataene som trengs for å bygge ordlistene og kjøre benchmarken.

  python tools/get_data.py          # laster bare ned det som mangler i build/cache/

Legger dem i build/cache/ (git tar dem ikke med):
  corpora/nob_newscrawl_2019_1M-sentences.txt   Leipzig Corpora Collection, CC BY 4.0
  corpora/eng_news_2023_300K-sentences.txt      Leipzig Corpora Collection, CC BY 4.0
  ordbok/nob/fullformsliste.txt                 Norsk ordbank bokmål 2005 (Språkbanken), CC BY 4.0
  ordbok/en_US/, ordbok/en_GB/                  SCOWL hunspell large (en-wl), MIT-lignende lisens

Dette bruker tools/build_data.py, tools/build_dict.py og tools/benchmark.py.
"""
from __future__ import annotations

import io
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "build" / "cache"
CORPORA = CACHE / "corpora"
ORDBOK = CACHE / "ordbok"

LEIPZIG = "https://downloads.wortschatz-leipzig.de/corpora/{}.tar.gz"
NOB_ORDBANK = ("https://www.nb.no/sbfil/leksikalske_databaser/ordbank/"
               "20220201_norsk_ordbank_nob_2005.tar.gz")
SCOWL = "https://github.com/en-wl/wordlist/releases/download/rel-2026.02.25/hunspell-{}-large-2026.02.25.zip"


def fetch(url: str) -> bytes:
    print(f"  laster ned {url}", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "AutoKorrektur-build"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def safe_members(tf: tarfile.TarFile, names: set[str]):
    for m in tf.getmembers():
        if m.isfile() and Path(m.name).name in names:
            m.name = Path(m.name).name                 # aldri skriv utenfor målmappen
            yield m


def corpus(name: str) -> None:
    target = CORPORA / f"{name}-sentences.txt"
    if target.exists():
        return
    CORPORA.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(fetch(LEIPZIG.format(name)))) as tf:
        tf.extractall(CORPORA, members=list(safe_members(tf, {target.name})), filter="data")


def ordbank() -> None:
    target = ORDBOK / "nob" / "fullformsliste.txt"
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(fetch(NOB_ORDBANK))) as tf:
        tf.extractall(target.parent, members=list(safe_members(tf, {target.name})), filter="data")


def scowl(region: str) -> None:
    folder = ORDBOK / region
    if (folder / f"{region}-large.dic").exists():
        return
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(fetch(SCOWL.format(region)))) as zf:
        for name in zf.namelist():
            base = Path(name).name
            if base.endswith((".dic", ".aff", ".txt")):
                with zf.open(name) as src, open(folder / base, "wb") as dst:
                    shutil.copyfileobj(src, dst)


def main() -> None:
    corpus("nob_newscrawl_2019_1M")
    corpus("eng_news_2023_300K")
    ordbank()
    scowl("en_US")
    scowl("en_GB")
    print("Alt ligger i build/cache/.")


if __name__ == "__main__":
    sys.exit(main())
