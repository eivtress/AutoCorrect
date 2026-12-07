"""
build_dict.py - bygger ordbøkene: alle gyldige ordformer, også sjeldne fagord ("flens", "klammer").

Kjør (fra prosjektmappen):
  python tools/build_dict.py --nob build/cache/ordbok/nob/fullformsliste.txt \
      --hunspell build/cache/ordbok/en_US/en_US-large build/cache/ordbok/en_GB/en_GB-large

Kilder:
  Norsk ordbank bokmål 2005 (Språkbanken, Nasjonalbiblioteket), CC BY 4.0
    https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-5/
  SCOWL / en-wl hunspell en_US-large og en_GB-large, (c) Kevin Atkinson m.fl., MIT-lignende lisens
    https://github.com/en-wl/wordlist

Utdata i data/:
  dict_nb.bin, dict_en.bin   sorterte 64-bits hash-verdier av hver ordform (se lexicon.word_hash).
  Bare "finnes ordet?" - ingen frekvens. Tar lite minne selv med over en halv million ord.
"""
from __future__ import annotations

import argparse
import re
import sys
from array import array
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from autokorrektur.keyboard_model import LETTERS  # noqa: E402
from autokorrektur.lexicon import word_hash  # noqa: E402


def ok(w: str) -> bool:
    return 2 <= len(w) <= 30 and set(w) <= LETTERS


def read_nob(path: Path) -> set[str]:
    out = set()
    with open(path, encoding="cp1252") as f:
        next(f)
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 4 or "eget" in p[3] or "prop" in p[3]:
                continue                                   # egennavn hører ikke hjemme her
            w = p[2]
            if w == w.lower() and ok(w):
                out.add(w)
    return out


def read_hunspell(base: Path) -> set[str]:
    """Utvider en hunspell-ordbok (.dic + .aff) til alle ordformer. Bare enkle PFX/SFX-regler."""
    rules: dict[str, tuple[str, bool, list]] = {}
    with open(base.with_suffix(".aff"), encoding="utf-8") as f:
        for line in f:
            p = line.split()
            if len(p) >= 4 and p[0] in ("PFX", "SFX") and p[2] in ("Y", "N") and p[3].isdigit():
                rules[p[1]] = (p[0], p[2] == "Y", [])
            elif len(p) >= 5 and p[0] in ("PFX", "SFX") and p[1] in rules:
                strip = "" if p[2] == "0" else p[2]
                add = "" if p[3] == "0" else p[3].split("/")[0]
                cond = re.compile((r"^" if p[0] == "PFX" else "") + p[4] + ("$" if p[0] == "SFX" else ""))
                rules[p[1]][2].append((strip, add, cond))

    def apply(word: str, flag: str) -> list[str]:
        kind, _, entries = rules[flag]
        res = []
        for strip, add, cond in entries:
            if not cond.search(word):
                continue
            if kind == "SFX":
                if strip and not word.endswith(strip):
                    continue
                res.append(word[:len(word) - len(strip)] + add)
            else:
                if strip and not word.startswith(strip):
                    continue
                res.append(add + word[len(strip):])
        return res

    out = set()
    with open(base.with_suffix(".dic"), encoding="utf-8") as f:
        next(f)                                            # antall ord
        for line in f:
            line = line.strip()
            if not line:
                continue
            word, _, flags = line.partition("/")
            if word != word.lower():
                continue                                   # egennavn og forkortelser
            flags = [c for c in flags if c in rules]
            forms = {word}
            sfx = [c for c in flags if rules[c][0] == "SFX"]
            pfx = [c for c in flags if rules[c][0] == "PFX"]
            for s in sfx:
                forms.update(apply(word, s))
            for p in pfx:
                for w in list(forms):
                    if w == word or rules[p][1]:
                        forms.update(apply(w, p))
            out.update(w for w in forms if ok(w))
    return out


def write(path: Path, words: set[str]) -> None:
    hashes = array("Q", sorted({word_hash(w) for w in words}))
    if sys.byteorder != "little":
        hashes.byteswap()
    path.write_bytes(hashes.tobytes())
    print(f"  {path.name}: {len(hashes)} ordformer, {path.stat().st_size / 1e6:.1f} MB")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nob", type=Path, required=True)
    ap.add_argument("--hunspell", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, default=ROOT / "data")
    a = ap.parse_args()
    nb = read_nob(a.nob)
    en = set()
    for base in a.hunspell:
        en |= read_hunspell(base)
    write(a.out / "dict_nb.bin", nb)
    write(a.out / "dict_en.bin", en)


if __name__ == "__main__":
    main()
