"""
lexicon.py - ordliste og ordpar-modell (språkmodellen).

  P(ord | forrige ord) = max(antall(forrige, ord) - D, 0) / n(forrige)  +  alpha(forrige) * P(ord)

Ordparene ligger i sorterte tall-arrayer (12 byte per par) og slås opp med binærsøk,
så hele modellen tar lite minne og lastes på et øyeblikk.
"""
from __future__ import annotations

import hashlib
import math
import struct
import sys
from array import array
from bisect import bisect_left
from pathlib import Path

NB, EN = "nb", "en"
LANGS = (NB, EN)
START = "<s>"
FLOOR = -23.0          # logp for et ord språket ikke kjenner
DICT_LOGP = -17.0      # ord som bare står i ordboka (fagord, sjeldne bøyninger): gyldige, men sjeldne


def word_hash(w: str) -> int:
    """Stabil 64-bits hash av et ord (ordbøkene lagres som sorterte hash-verdier)."""
    return int.from_bytes(hashlib.blake2b(w.encode("utf-8"), digest_size=8).digest(), "little")


class WordSet:
    """Sortert array av hash-verdier: "finnes ordet?" for over en halv million ord med lite minne."""

    def __init__(self, path: Path | None = None) -> None:
        self.h = array("Q")
        if path is not None and path.exists():
            self.h.frombytes(path.read_bytes())
            if sys.byteorder != "little":
                self.h.byteswap()

    def __len__(self) -> int:
        return len(self.h)

    def __contains__(self, w: str) -> bool:
        if not self.h:
            return False
        k = word_hash(w)
        i = bisect_left(self.h, k)
        return i < len(self.h) and self.h[i] == k


class Bigrams:
    def __init__(self, path: Path):
        with open(path, "rb") as f:
            head = f.read(20)
            if head[:4] != b"AKBG":
                raise ValueError(f"{path} er ikke en ordpar-fil")
            _ver, n_words, n_pairs, self.discount = struct.unpack("<IIIf", head[4:])
            self.keys = array("Q")
            self.keys.fromfile(f, n_pairs)
            self.counts = array("I")
            self.counts.fromfile(f, n_pairs)
            self.n_prev = array("I")
            self.n_prev.fromfile(f, n_words)
            self.alpha = array("f")
            self.alpha.fromfile(f, n_words)

    def count(self, prev: int, word: int) -> int:
        k = (prev << 20) | word
        i = bisect_left(self.keys, k)
        if i < len(self.keys) and self.keys[i] == k:
            return self.counts[i]
        return 0


class Lexicon:
    def __init__(self) -> None:
        self.ids: dict[str, int] = {}
        self.words: list[str] = []
        self.uni: dict[str, list[float]] = {NB: [], EN: []}   # logp per ord-id
        self.proper: set[str] = set()
        self.bigrams: dict[str, Bigrams | None] = {NB: None, EN: None}
        self.extra: dict[str, float] = {}                    # ord lagt til av brukeren / læring
        self.dict: dict[str, WordSet] = {NB: WordSet(), EN: WordSet()}   # fullstendige ordbøker

    # ------------------------------------------------------------ lasting
    def load(self, data_dir: Path) -> None:
        nb, en = self.uni[NB], self.uni[EN]
        with open(data_dir / "lexicon.tsv", encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                w, a, b, flags = line.rstrip("\n").split("\t")
                self.ids[w] = len(self.words)
                self.words.append(w)
                nb.append(float(a) if a else FLOOR)
                en.append(float(b) if b else FLOOR)
                if "N" in flags:
                    self.proper.add(w)
        for lang in LANGS:
            self.dict[lang] = WordSet(data_dir / f"dict_{lang}.bin")
            p = data_dir / f"bigrams_{lang}.bin"
            if p.exists():
                b = Bigrams(p)
                if len(b.n_prev) == len(self.words):
                    self.bigrams[lang] = b

    def add_word(self, w: str, logp: float = -14.0) -> None:
        """Ord brukeren har lært oss. Gjelder begge språk."""
        if w not in self.ids:
            self.extra[w] = max(self.extra.get(w, FLOOR), logp)

    # ------------------------------------------------------------ oppslag
    def __contains__(self, w: str) -> bool:
        return w in self.ids or w in self.extra or w in self.dict[NB] or w in self.dict[EN]

    def counted(self, w: str) -> bool:
        """Rask sjekk uten ordbøkene (brukes for de mange to-feil-kandidatene)."""
        return w in self.ids or w in self.extra

    def in_dict_only(self, w: str) -> bool:
        """Står bare i ordboka (ikke i tekstene vi har telt): gyldig, men vi vet ikke hvor vanlig."""
        return w not in self.ids and w not in self.extra and (w in self.dict[NB] or w in self.dict[EN])

    def known_in(self, w: str, lang: str) -> bool:
        return self.logp(w, lang) > FLOOR

    def logp(self, w: str, lang: str) -> float:
        i = self.ids.get(w)
        lp = self.extra.get(w, FLOOR) if i is None else self.uni[lang][i]
        if lp < DICT_LOGP and w in self.dict[lang]:
            return DICT_LOGP
        return lp

    def logp_given(self, w: str, prev: str | None, lang: str) -> float:
        """log P(w | prev) for ett språk. prev=None: ingen kontekst."""
        uni = self.logp(w, lang)
        b = self.bigrams[lang]
        if prev is None or b is None:
            return uni
        pi = self.ids.get(prev)
        wi = self.ids.get(w)
        if pi is None:
            return uni
        n = b.n_prev[pi]
        if n == 0:
            return uni
        c = b.count(pi, wi) if wi is not None else 0
        p = b.alpha[pi] * math.exp(uni)
        if c:
            p += (c - b.discount) / n
        return math.log(p) if p > 0 else FLOOR
