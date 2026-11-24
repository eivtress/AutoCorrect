"""
engine.py - rettemotoren (ingen avhengigheter, kjører på alle plattformer).

Idé ("noisy channel"): gitt ordet du skrev, finn det ordet du mest sannsynlig mente.
  score(kandidat) = K * tastefeil_kostnad(skrevet -> kandidat) - ln(frekvens(kandidat))
  Lavest score vinner.

Tastefeil-kostnaden er vektet etter hvordan folk faktisk bommer på et tastatur:
  - nabotast (s i stedet for d)            billig
  - to bokstaver byttet om (ei <-> ie)     billig
  - dobbeltbokstav mangler / er for mye    billig
  - ekstra bokstav ved siden av riktig     middels
  - manglende bokstav                      middels
  - helt feil bokstav                      dyrt
"""
from __future__ import annotations

import math
import re
from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ALPHABET = "abcdefghijklmnopqrstuvwxyzæøå"
_ALPHA = frozenset(ALPHABET)

# Norsk tastaturoppsett (QWERTY med å, ø, æ), med forskyvning per rad
_ROWS = ("qwertyuiopå", "asdfghjkløæ", "zxcvbnm")
_ROW_OFFSET = (0.0, 0.25, 0.75)

_POS: dict[str, tuple[float, float]] = {}
for _r, (_row, _off) in enumerate(zip(_ROWS, _ROW_OFFSET)):
    for _i, _c in enumerate(_row):
        _POS[_c] = (_i + _off, float(_r))


def _dist(a: str, b: str) -> float:
    (x1, y1), (x2, y2) = _POS[a], _POS[b]
    return math.hypot(x1 - x2, y1 - y2)


NEIGH: dict[str, set[str]] = {
    a: {b for b in _POS if b != a and _dist(a, b) < 1.5} for a in _POS
}

# Tegn folk ofte bytter fordi æøå mangler på engelske tastaturer / i hodet
_VOWEL_PAIRS = {("å", "a"), ("a", "å"), ("ø", "o"), ("o", "ø"), ("æ", "e"), ("e", "æ"), ("æ", "a"), ("a", "æ")}

# Substitusjoner som tillates i andre redigeringssteg (holder kandidatmengden liten)
SUBS: dict[str, str] = {
    c: "".join(sorted(NEIGH[c] | {b for a, b in _VOWEL_PAIRS if a == c})) for c in _POS
}

TRANS_COST = 0.4


def _sub_cost(a: str, b: str) -> float:
    if a == b:
        return 0.0
    if (a, b) in _VOWEL_PAIRS:
        return 0.5
    if a in _POS and b in _POS:
        d = _dist(a, b)
        if d < 1.1:
            return 0.3
        if d < 1.5:
            return 0.4
    return 1.0


def _extra_cost(s: str, i: int) -> float:
    """Kostnad for at s[i] er en overflødig bokstav i det skrevne ordet."""
    c = s[i]
    if (i > 0 and s[i - 1] == c) or (i + 1 < len(s) and s[i + 1] == c):
        return 0.35  # dobbelttrykk
    nb = NEIGH.get(c, ())
    for j in (i - 1, i + 1):
        if 0 <= j < len(s) and s[j] in nb:
            return 0.5  # tastet ved siden av riktig tast
    return 1.0


def _missing_cost(t: str, j: int) -> float:
    """Kostnad for at t[j] (i det tiltenkte ordet) mangler i det skrevne."""
    c = t[j]
    if (j > 0 and t[j - 1] == c) or (j + 1 < len(t) and t[j + 1] == c):
        return 0.5  # dobbeltbokstav ble til enkelt
    return 0.9


def weighted_distance(s: str, t: str) -> float:
    n, m = len(s), len(t)
    extra = [_extra_cost(s, i) for i in range(n)]
    miss = [_missing_cost(t, j) for j in range(m)]
    d = [[0.0] * (m + 1) for _ in range(n + 1)]
    for j in range(1, m + 1):
        d[0][j] = d[0][j - 1] + miss[j - 1]
    for i in range(1, n + 1):
        d[i][0] = d[i - 1][0] + extra[i - 1]
        si = s[i - 1]
        for j in range(1, m + 1):
            tj = t[j - 1]
            best = d[i - 1][j - 1] + (0.0 if si == tj else _sub_cost(si, tj))
            v = d[i - 1][j] + extra[i - 1]
            if v < best:
                best = v
            v = d[i][j - 1] + miss[j - 1]
            if v < best:
                best = v
            if i > 1 and j > 1 and si == t[j - 2] and s[i - 2] == tj:
                v = d[i - 2][j - 2] + TRANS_COST
                if v < best:
                    best = v
            d[i][j] = best
    return d[n][m]


def _edits1(w: str, all_subs: bool) -> set[str]:
    splits = [(w[:i], w[i:]) for i in range(len(w) + 1)]
    out = {a + b[1:] for a, b in splits if b}                              # utelatt tegn
    out |= {a + b[1] + b[0] + b[2:] for a, b in splits if len(b) > 1}     # ombytte
    if all_subs:
        out |= {a + c + b[1:] for a, b in splits if b for c in ALPHABET}
    else:
        out |= {a + c + b[1:] for a, b in splits if b for c in SUBS.get(b[0], "")}
    out |= {a + c + b for a, b in splits for c in ALPHABET}                # manglende tegn
    out.discard(w)
    return out


# Engelske sammentrekninger uten apostrof. Ingen av disse er vanlige ord, så de rettes alltid.
CONTRACTIONS = {
    "dont": "don't", "doesnt": "doesn't", "didnt": "didn't", "isnt": "isn't", "wasnt": "wasn't",
    "arent": "aren't", "werent": "weren't", "couldnt": "couldn't", "wouldnt": "wouldn't",
    "shouldnt": "shouldn't", "mustnt": "mustn't", "neednt": "needn't", "hasnt": "hasn't",
    "havent": "haven't", "hadnt": "hadn't", "cant": "can't", "wont": "won't", "aint": "ain't",
    "im": "I'm", "ive": "I've", "youre": "you're", "youve": "you've", "youll": "you'll", "youd": "you'd",
    "theyre": "they're", "theyve": "they've", "theyll": "they'll", "theyd": "they'd", "weve": "we've",
    "thats": "that's", "whats": "what's", "theres": "there's", "heres": "here's", "wheres": "where's",
    "whos": "who's", "hows": "how's", "itll": "it'll", "thatll": "that'll", "shes": "she's",
    "wouldve": "would've", "couldve": "could've", "shouldve": "should've", "mightve": "might've",
    "mustve": "must've", "yall": "y'all",
}
# Disse er også vanlige ord ("id", "lets", norsk "hes"), så de rettes bare når du skriver engelsk.
CONTRACTIONS_EN = {"id": "I'd", "hes": "he's", "lets": "let's"}

NB, EN = 1, 2


@dataclass
class Correction:
    original: str
    corrected: str
    cost: float = 0.0
    score: float = 0.0


class Engine:
    def __init__(self, K: float = 8.0, scale: float = 1.0):
        self.K = K
        self.scale = scale               # >1 = mer aggressiv, <1 = mer forsiktig
        self.logp: dict[str, float] = {}
        self.mask: dict[str, int] = {}
        self.ignore: set[str] = set()    # ord som aldri skal rettes
        self.replacements: dict[str, str] = {}
        self.recent: deque[int] = deque(maxlen=6)
        self.last_lang = 0
        self.undo_counts: dict[str, int] = {}
        self._cands = lru_cache(maxsize=20000)(self._candidates_uncached)

    # ---------------------------------------------------------------- ordlister
    def load_wordlists(self, nb: Path | None, en: Path | None, min_nb: int = 30, min_en: int = 150) -> None:
        lp = {NB: {}, EN: {}}
        for bit, path, min_count in ((NB, nb, min_nb), (EN, en, min_en)):
            if not path or not Path(path).exists():
                continue
            rows = []
            for line in Path(path).read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) != 2 or not parts[1].isdigit():
                    continue
                w, c = parts[0].lower(), int(parts[1])
                if c < min_count or not (_ALPHA >= set(w)):
                    continue
                rows.append((w, c))
            total = sum(c for _, c in rows) or 1
            for w, c in rows:
                lp[bit][w] = math.log(c / total)
        # Ord som i praksis bare hører til ett språk (f.eks. norske ord lekket inn i den engelske listen)
        for w in set(lp[NB]) | set(lp[EN]):
            a, b = lp[NB].get(w), lp[EN].get(w)
            m = (NB if a is not None else 0) | (EN if b is not None else 0)
            if a is not None and b is not None:
                if a - b > 3:
                    m = NB
                elif b - a > 3:
                    m = EN
            vals = [v for v in ((a if m & NB else None), (b if m & EN else None)) if v is not None]
            self.logp[w] = max(vals)
            self.mask[w] = m
        # Sørg for at alle sammentrekninger finnes, så f.eks. "dosent" -> "doesnt" -> "doesn't"
        for w in CONTRACTIONS:
            if w not in self.logp:
                self.logp[w], self.mask[w] = -14.0, EN
        self._cands.cache_clear()

    def load_user_files(self, words: Path | None, replacements: Path | None, learned: Path | None = None) -> None:
        for p in (words, learned):
            if p and Path(p).exists():
                for line in Path(p).read_text(encoding="utf-8").splitlines():
                    line = line.strip().lower()
                    if line and not line.startswith("#"):
                        self.ignore.add(line)
        if replacements and Path(replacements).exists():
            for line in Path(replacements).read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    a, b = line.split("=", 1)
                    self.replacements[a.strip().lower()] = b.strip()

    # ---------------------------------------------------------------- språkkontekst
    def observe(self, word: str) -> None:
        w = word.lower().replace("'", "").replace("’", "")
        m = self.mask.get(w, 0)
        m = m if m in (NB, EN) else 0
        self.recent.append(m)
        self.last_lang = m

    def _contraction(self, low: str) -> str | None:
        if low in CONTRACTIONS:
            return CONTRACTIONS[low]
        if low in CONTRACTIONS_EN and (self._pref() == EN or self.last_lang == EN):
            return CONTRACTIONS_EN[low]
        return None

    def _pref(self) -> int:
        n_nb = sum(1 for m in self.recent if m == NB)
        n_en = sum(1 for m in self.recent if m == EN)
        if n_en >= n_nb + 2:
            return EN
        if n_nb >= n_en + 2:
            return NB
        return 0

    # ---------------------------------------------------------------- kandidater
    def _candidates_uncached(self, w: str) -> tuple[tuple[str, float], ...]:
        logp = self.logp
        if len(w) > 14:
            found = {c for c in _edits1(w, True) if c in logp}
        else:
            e1 = _edits1(w, True)
            found = {c for c in e1 if c in logp}
            if len(w) <= 12:
                r1 = _edits1(w, False)
                for x in r1:
                    for y in _edits1(x, False):
                        if y in logp:
                            found.add(y)
                    if x in logp:
                        found.add(x)
        found.discard(w)
        out = []
        for c in found:
            cost = weighted_distance(w, c)
            if cost <= 2.2:
                out.append((c, cost))
        return tuple(out)

    def suggest(self, low: str):
        """Brukes også til å forvarme hurtigbufferen mens du skriver."""
        return self._cands(low)

    def _max_cost(self, n: int) -> float:
        base = {2: 0.5, 3: 0.9, 4: 1.2}.get(n, 1.5 if n <= 6 else 1.9)
        return base * self.scale

    # ---------------------------------------------------------------- hovedfunksjon
    def correct(self, typed: str, allow_capitalized: bool = True) -> Correction | None:
        n = len(typed)
        low = typed.lower()
        if n == 1:
            if low == "i" and self._pref() == EN:
                return Correction(typed, "I")
            return None
        if n > 30:
            return None
        if not (_ALPHA >= set(low)):
            return None

        # Store/små bokstaver
        if typed.isupper():
            return None                                            # NATO, BIM, IFC ...
        case_fixed = False
        if re.fullmatch(r"[A-ZÆØÅ]{2}[a-zæøå]+", typed):             # "HAllo" -> "Hallo"
            case = "title"
            case_fixed = True
        elif typed == low:
            case = "lower"
        elif typed == low.capitalize():
            case = "title"
        else:
            return None                                            # camelCase, iPhone ...
        if case == "title" and not allow_capitalized and not case_fixed:
            return None                                            # trolig et navn midt i en setning

        def finish(word: str, cost=0.0, score=0.0) -> Correction:
            if case == "title":
                word = word[:1].upper() + word[1:]
            return Correction(typed, word, cost, score)

        if low in self.ignore:
            return None

        if low in self.replacements:
            return finish(self.replacements[low])

        pref = self._pref()
        contr = self._contraction(low)
        if contr:
            return finish(contr)

        if low in self.logp:
            if case_fixed:
                return finish(low)
            # Sjelden skrivemåte (typisk støy i ordlisten) der bare æ/ø/å mangler, f.eks. "pa" -> "på".
            # Gjelder ikke andre feil: et sjeldent, men ekte ord som "hes" skal ikke bli "yes".
            lp = self.logp[low]
            if lp < -8.5:
                best, best_lp = None, lp + 4.0
                for c, cost in self._cands(low):
                    # bare like lange ord (bytte av én tast), aldri fjerning av bokstaver: "hes" skal ikke bli "he"
                    if (len(c) == n and self.logp[c] >= best_lp
                            and all(a == b or (a, b) in _VOWEL_PAIRS for a, b in zip(low, c))):
                        best, best_lp = c, self.logp[c]
                if best:
                    return finish(best, 0.5)
            return None

        maxc = self._max_cost(n)
        best = None
        best_score = 1e9
        for c, cost in self._cands(low):
            if cost > maxc:
                continue
            s = self.K * cost - self.logp[c]
            if pref and self.mask[c] & pref:
                s -= 0.8
            if s < best_score:
                best, best_score, best_cost = c, s, cost
        if best is None:
            return None
        return finish(self._contraction(best) or best, best_cost, best_score)

    # ---------------------------------------------------------------- læring
    def note_undo(self, word: str) -> bool:
        """Brukeren angret en rettelse. Returnerer True når ordet bør lagres permanent."""
        w = word.lower()
        self.ignore.add(w)
        self.undo_counts[w] = self.undo_counts.get(w, 0) + 1
        return self.undo_counts[w] >= 2
