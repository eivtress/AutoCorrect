"""
keyboard_model.py - hvor tastene ligger på et norsk tastatur, og hva en tastefeil "koster".

Kostnaden brukes av rettemotoren: billig feil = sannsynlig feil.
  nabotast (p -> å, s -> d)          0.30
  to bokstaver byttet om (ie <-> ei)  0.40
  dobbeltbokstav for mye / for lite   0.35 / 0.50
  ekstra tast ved siden av riktig     0.50
  manglende bokstav                   0.90
  helt feil tast                      1.00
"""
from __future__ import annotations

import math

ALPHABET = "abcdefghijklmnopqrstuvwxyzæøåéü"
LETTERS = frozenset(ALPHABET)

# Norsk ISO-tastatur. Radene er forskjøvet slik de faktisk er.
_ROWS = ("qwertyuiopå", "asdfghjkløæ", "zxcvbnm")
_ROW_OFFSET = (0.0, 0.25, 0.75)

POS: dict[str, tuple[float, float]] = {}
for _r, (_row, _off) in enumerate(zip(_ROWS, _ROW_OFFSET)):
    for _i, _c in enumerate(_row):
        POS[_c] = (_i + _off, float(_r))


def key_distance(a: str, b: str) -> float:
    (x1, y1), (x2, y2) = POS[a], POS[b]
    return math.hypot(x1 - x2, y1 - y2)


NEIGHBOURS: dict[str, frozenset[str]] = {
    a: frozenset(b for b in POS if b != a and key_distance(a, b) < 1.5) for a in POS
}

# Bokstaver folk forveksler fordi æøå mangler (engelsk tastatur, vane) eller aksent glemmes
LOOKALIKE = {
    ("å", "a"), ("a", "å"), ("ø", "o"), ("o", "ø"), ("æ", "e"), ("e", "æ"), ("æ", "a"), ("a", "æ"),
    ("e", "é"), ("é", "e"), ("u", "ü"), ("ü", "u"),
}
VOWELS = frozenset("aeiouyæøå")

# Erstatninger vi prøver i andre redigeringssteg (holder kandidatmengden liten og rask)
CLOSE_SUBS: dict[str, str] = {
    c: "".join(sorted(NEIGHBOURS.get(c, frozenset()) | {b for a, b in LOOKALIKE if a == c}))
    for c in ALPHABET
}

TRANSPOSE_COST = 0.40
FIRST_LETTER_EXTRA = 0.15     # folk bommer sjeldnere på første bokstav


def sub_cost(a: str, b: str) -> float:
    if a == b:
        return 0.0
    if (a, b) in LOOKALIKE:
        return 0.45
    if a in POS and b in POS:
        d = key_distance(a, b)
        if d < 1.1:
            return 0.30
        if d < 1.5:
            return 0.40
    return 1.0


def extra_cost(s: str, i: int) -> float:
    """s[i] er en overflødig bokstav i det skrevne ordet."""
    c = s[i]
    if (i > 0 and s[i - 1] == c) or (i + 1 < len(s) and s[i + 1] == c):
        return 0.35                                   # dobbelttrykk
    nb = NEIGHBOURS.get(c, ())
    for j in (i - 1, i + 1):
        if 0 <= j < len(s) and s[j] in nb:
            return 0.50                               # traff nabotasten i tillegg
    return 1.0


def missing_cost(t: str, j: int) -> float:
    """t[j] (i ordet du mente) mangler i det du skrev."""
    c = t[j]
    if (j > 0 and t[j - 1] == c) or (j + 1 < len(t) and t[j + 1] == c):
        return 0.50                                   # dobbeltbokstav ble enkel
    return 0.90


def typo_cost(s: str, t: str) -> float:
    """Vektet Damerau-Levenshtein: hvor 'dyrt' det er å ha skrevet s når du mente t."""
    n, m = len(s), len(t)
    extra = [extra_cost(s, i) for i in range(n)]
    miss = [missing_cost(t, j) for j in range(m)]
    prev2: list[float] | None = None
    prev = [0.0] * (m + 1)
    for j in range(1, m + 1):
        prev[j] = prev[j - 1] + miss[j - 1]
    for i in range(1, n + 1):
        cur = [prev[0] + extra[i - 1]] + [0.0] * m
        si = s[i - 1]
        for j in range(1, m + 1):
            tj = t[j - 1]
            best = prev[j - 1] + (0.0 if si == tj else sub_cost(si, tj))
            v = prev[j] + extra[i - 1]
            if v < best:
                best = v
            v = cur[j - 1] + miss[j - 1]
            if v < best:
                best = v
            if prev2 is not None and j > 1 and si == t[j - 2] and s[i - 2] == tj:
                v = prev2[j - 2] + TRANSPOSE_COST
                if v < best:
                    best = v
            cur[j] = best
        prev2, prev = prev, cur
    cost = prev[m]
    if s and t and s[0] != t[0] and not (len(s) > 1 and len(t) > 1 and s[0] == t[1] and s[1] == t[0]):
        cost += FIRST_LETTER_EXTRA
    return cost


def edits1(w: str, full: bool) -> set[str]:
    """Alle ord ett redigeringssteg unna. full=False bruker bare sannsynlige erstatninger/innsettinger."""
    out: set[str] = set()
    n = len(w)
    for i in range(n + 1):
        a, b = w[:i], w[i:]
        if b:
            out.add(a + b[1:])                                     # utelatt
            subs = ALPHABET if full else CLOSE_SUBS.get(b[0], "")
            for c in subs:
                out.add(a + c + b[1:])                             # erstattet
            if len(b) > 1:
                out.add(a + b[1] + b[0] + b[2:])                   # ombytte
        if full:
            ins = ALPHABET
        else:                                                      # sannsynlige manglende bokstaver
            near = set(VOWELS)
            for j in (i - 1, i):
                if 0 <= j < n:
                    near.add(w[j])
                    near |= NEIGHBOURS.get(w[j], frozenset())
            ins = near
        for c in ins:
            out.add(a + c + b)                                     # manglende
    out.discard(w)
    return out
