"""Kjør:  python selftest.py   - måler rettekvaliteten på simulerte tastefeil."""
import random, sys, time
from pathlib import Path
from engine import Engine, NEIGH, ALPHABET

HERE = Path(__file__).parent

def make_engine(**kw):
    e = Engine(**kw)
    e.load_wordlists(HERE / "data/nb_50k.txt", HERE / "data/en_50k.txt")
    return e

def noisy(w, rng):
    kinds = ["sub_n"] * 40 + ["trans"] * 15 + ["omit"] * 15 + ["ins_n"] * 12 + ["dup"] * 8 + ["sub_r"] * 5 + ["omit_dbl"] * 5
    k = rng.choice(kinds)
    i = rng.randrange(len(w))
    if k == "sub_n" and w[i] in NEIGH:
        return w[:i] + rng.choice(sorted(NEIGH[w[i]])) + w[i + 1:]
    if k == "trans" and i < len(w) - 1:
        return w[:i] + w[i + 1] + w[i] + w[i + 2:]
    if k == "omit":
        return w[:i] + w[i + 1:]
    if k == "ins_n" and w[i] in NEIGH:
        return w[:i] + rng.choice(sorted(NEIGH[w[i]])) + w[i:]
    if k == "dup":
        return w[:i] + w[i] + w[i:]
    if k == "sub_r":
        return w[:i] + rng.choice(ALPHABET) + w[i + 1:]
    return w[:i] + w[i] + w[i:]

def run(n=6000, seed=1, two_err=0.25, engine=None):
    rng = random.Random(seed)
    e = engine or make_engine()
    words = [w for w in e.logp if len(w) >= 3]
    weights = [pow(2.718281828, e.logp[w]) for w in words]
    ok = wrong = none = valid = 0
    t_max = 0.0
    bad = []
    for _ in range(n):
        w = rng.choices(words, weights)[0]
        t = noisy(w, rng)
        if len(w) >= 6 and rng.random() < two_err:
            t = noisy(t, rng)
        if t == w:
            continue
        if t in e.logp:
            valid += 1          # feilen ble et annet gyldig ord - umulig å oppdage uten setningskontekst
            continue
        t0 = time.perf_counter()
        r = e.correct(t)
        t_max = max(t_max, time.perf_counter() - t0)
        if r is None:
            none += 1
        elif r.corrected == w:
            ok += 1
        else:
            wrong += 1
            if len(bad) < 15:
                bad.append((t, w, r.corrected))
    tot = ok + wrong + none
    print(f"Testet {tot} ugyldige skrivefeil (pluss {valid} som ble andre gyldige ord)")
    print(f"  Rettet riktig : {ok / tot:6.1%}")
    print(f"  Feil rettelse : {wrong / tot:6.1%}")
    print(f"  Ikke rettet   : {none / tot:6.1%}")
    print(f"  Tregeste enkeltoppslag: {t_max * 1000:.0f} ms")
    for t, w, c in bad:
        print(f"    skrev {t!r:16} mente {w!r:14} fikk {c!r}")
    return ok / tot, wrong / tot

if __name__ == "__main__":
    t0 = time.perf_counter()
    e = make_engine()
    print(f"Lastet {len(e.logp)} ord på {time.perf_counter() - t0:.1f} s")
    run(engine=e)
