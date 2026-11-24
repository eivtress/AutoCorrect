"""
benchmark.py - måler rettekvaliteten på setninger modellen ALDRI har sett (hver 50. setning i korpuset).

  python tools/benchmark.py --nb <nob-sentences.txt> [--en <eng-sentences.txt>] [--n 3000]

Måler to ting:
  1. Falske rettelser: riktig skrevne ord som motoren likevel endrer (skal være nær 0).
  2. Skrivefeil: ett ord per setning får en realistisk tastefeil. Hvor ofte blir det rettet riktig?
"""
from __future__ import annotations

import argparse
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from autokorrektur.engine import Engine  # noqa: E402
from autokorrektur.keyboard_model import ALPHABET, NEIGHBOURS  # noqa: E402
from autokorrektur.lexicon import START, Lexicon  # noqa: E402
from build_data import read_sentences  # noqa: E402

WORD = re.compile(r"[A-Za-zÆØÅæøå]+|[.!?]|[^\sA-Za-zÆØÅæøå]")


def noisy(w: str, rng: random.Random) -> str:
    kinds = ["sub_n"] * 40 + ["trans"] * 15 + ["omit"] * 15 + ["ins_n"] * 12 + ["dup"] * 8 + ["sub_r"] * 5 + ["omit_dbl"] * 5
    k = rng.choice(kinds)
    i = rng.randrange(len(w))
    if k == "sub_n" and w[i] in NEIGHBOURS:
        return w[:i] + rng.choice(sorted(NEIGHBOURS[w[i]])) + w[i + 1:]
    if k == "trans" and i < len(w) - 1:
        return w[:i] + w[i + 1] + w[i] + w[i + 2:]
    if k == "omit" and len(w) > 2:
        return w[:i] + w[i + 1:]
    if k == "ins_n" and w[i] in NEIGHBOURS:
        return w[:i] + rng.choice(sorted(NEIGHBOURS[w[i]])) + w[i:]
    if k == "dup":
        return w[:i] + w[i] + w[i:]
    if k == "sub_r":
        return w[:i] + rng.choice(ALPHABET[:29]) + w[i + 1:]
    return w[:i] + w[i] + w[i:]


def sentences(path: Path, n: int):
    out = []
    for s in read_sentences(path, holdout=True):
        toks = WORD.findall(s)
        if 5 <= len(toks) <= 40:
            out.append(toks)
        if len(out) >= n:
            break
    return out


def run(eng: Engine, sents, rng, label: str):
    fp = words = 0
    fp_examples = []
    ok = wrong = none = became_word = 0
    wrong_examples = []
    none_examples = []
    t_max = 0.0
    for toks in sents:
        eng.reset_language()
        prev, first = START, True
        typo_at = None
        cands = [i for i, t in enumerate(toks) if t.isalpha() and len(t) >= 2 and t.islower()]
        if cands:
            typo_at = rng.choice(cands)
        for i, t in enumerate(toks):
            if not t.isalpha():
                prev = START if t in ".!?" else None
                continue
            if i == typo_at:
                typed = noisy(t, rng)
                if typed == t:
                    pass
                else:
                    t0 = time.perf_counter()
                    r = eng.correct(typed, prev, sentence_start=first)
                    t_max = max(t_max, time.perf_counter() - t0)
                    got = r.corrected if r else typed
                    if typed.lower() in eng.lex and r is None:
                        became_word += 1
                    elif got == t:
                        ok += 1
                    elif r is None:
                        none += 1
                        if len(none_examples) < 15:
                            none_examples.append((typed, t))
                    else:
                        wrong += 1
                        if len(wrong_examples) < 12:
                            wrong_examples.append((typed, t, got))
            else:
                words += 1
                r = eng.correct(t, prev, sentence_start=first)
                if r is not None and r.corrected != t:
                    fp += 1
                    if len(fp_examples) < 25:
                        fp_examples.append((prev, t, r.corrected))
            eng.observe(t)
            prev, first = t.lower(), False
    tot = ok + wrong + none
    print(f"\n=== {label}: {len(sents)} setninger, {words} riktige ord ===")
    print(f"Falske rettelser: {fp} av {words} ord ({fp / max(words, 1):.3%})")
    for p, t, c in fp_examples:
        print(f"    [{p}] {t!r} -> {c!r}")
    print(f"Skrivefeil som ga ugyldig ord: {tot}  (+ {became_word} som ble et annet gyldig ord og ikke ble rettet)")
    print(f"  Rettet riktig : {ok / max(tot, 1):6.1%}")
    print(f"  Feil rettelse : {wrong / max(tot, 1):6.1%}")
    print(f"  Ikke rettet   : {none / max(tot, 1):6.1%}")
    print(f"  Tregeste oppslag: {t_max * 1000:.0f} ms")
    for t, w, c in wrong_examples:
        print(f"    skrev {t!r:16} mente {w!r:14} fikk {c!r}")
    print("  Eksempler som ikke ble rettet:")
    for t, w in none_examples:
        print(f"    skrev {t!r:16} mente {w!r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nb", type=Path)
    ap.add_argument("--en", type=Path)
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--aggr", type=float, default=1.0)
    a = ap.parse_args()
    lex = Lexicon()
    lex.load(ROOT / "data")
    for path, lang in ((a.nb, "nb"), (a.en, "en")):
        if path:
            eng = Engine(lex, a.aggr, prefer=lang)
            run(eng, sentences(path, a.n), random.Random(1), lang)


if __name__ == "__main__":
    main()
