"""
build_data.py - bygger ordlisten og ordpar-modellen appen bruker, fra tekstkorpus.

Kjør (fra prosjektmappen):
  python tools/build_data.py --nb <nob-sentences.txt> --en <eng-sentences.txt> \
      --nb-extra tools/sources/nb_50k.txt --en-extra tools/sources/en_50k.txt

Korpus: Leipzig Corpora Collection (https://wortschatz.uni-leipzig.de), CC BY 4.0.
  nob_newscrawl_2019_1M  (norske nyheter, 1 mill. setninger)
  eng_news_2023_300K     (engelske nyheter, 300 000 setninger)
Ekstra ordlister (valgfritt): hermitdave/FrequencyWords (filmtekster, CC BY-SA 4.0) - gir hverdagsord
  som "jeg", "deg", "ok" som nyheter har lite av.

Utdata i data/:
  lexicon.tsv          ord <tab> logp_nb <tab> logp_en <tab> flagg      (radnummer = ord-id)
  bigrams_nb.bin       ordpar for norsk  (se lexicon.py for format)
  bigrams_en.bin       ordpar for engelsk
"""
from __future__ import annotations

import argparse
import math
import re
import struct
import sys
from array import array
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from autokorrektur.keyboard_model import LETTERS  # noqa: E402

START = "<s>"
TOKEN = re.compile(r"[A-Za-zÆØÅæøåÉéÜü]+(?:'[A-Za-z]+)?|[.!?]|[,;:()\"«»—–]")
SENT_END = {".", "!", "?"}
MAX_LEN = 30


def is_word(w: str) -> bool:
    return 1 <= len(w) <= MAX_LEN and all(c in LETTERS or c == "'" for c in w)


HOLDOUT = 50     # hver 50. setning brukes ikke i modellen, men til å teste den (tools/benchmark.py)


def read_sentences(path: Path, holdout: bool = False):
    """holdout=False: setningene modellen lærer av. holdout=True: bare testsetningene."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f):
            if (n % HOLDOUT == 0) != holdout:
                continue
            tab = line.find("\t")
            yield line[tab + 1:] if tab >= 0 else line


def count_corpus(path: Path):
    """Første gjennomgang: ordfrekvens + hvor ofte ordet skrives med stor forbokstav midt i en setning."""
    uni: Counter = Counter()
    cap: Counter = Counter()          # stor forbokstav, ikke først i setningen
    mid: Counter = Counter()          # alle forekomster som ikke er først i setningen
    n_sent = 0
    for sent in read_sentences(path):
        n_sent += 1
        first = True
        for tok in TOKEN.findall(sent):
            if tok in SENT_END:
                first = True
                continue
            if not tok[0].isalpha():
                continue
            low = tok.lower()
            if not is_word(low):
                first = False
                continue
            uni[low] += 1
            if not first:
                mid[low] += 1
                if tok[0].isupper():
                    cap[low] += 1
            first = False
    return uni, cap, mid, n_sent


def read_extra(path: Path | None) -> Counter:
    c: Counter = Counter()
    if path and path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            p = line.split()
            if len(p) == 2 and p[1].isdigit() and is_word(p[0].lower()):
                c[p[0].lower()] += int(p[1])
    return c


def unigram_logp(news: Counter, extra: Counter, min_news: int, min_extra: int, news_weight: float):
    """Blander nyhetsfrekvens og hverdagsspråk. Ord må finnes nok ganger i minst én av kildene."""
    vocab = {w for w, c in news.items() if c >= min_news} | {w for w, c in extra.items() if c >= min_extra}
    tn = sum(news[w] for w in vocab) or 1
    te = sum(extra[w] for w in vocab) or 1
    wn, we = (news_weight, 1 - news_weight) if extra else (1.0, 0.0)
    out = {}
    for w in vocab:
        p = wn * news[w] / tn + we * extra[w] / te
        if p > 0:
            out[w] = math.log(p)
    return out


def count_bigrams(path: Path, ids: dict[str, int]) -> Counter:
    """Andre gjennomgang: ordpar (forrige ord, ord). Komma, kolon osv. bryter kjeden."""
    big: Counter = Counter()
    s_id = ids[START]
    shift = 20
    for sent in read_sentences(path):
        prev = s_id
        for tok in TOKEN.findall(sent):
            if tok in SENT_END:
                prev = s_id
                continue
            if not tok[0].isalpha():
                prev = -1
                continue
            i = ids.get(tok.lower(), -1)
            if i >= 0 and prev >= 0:
                big[(prev << shift) | i] += 1
            prev = i
    return big


def write_bigrams(path: Path, big: Counter, n_words: int, min_count: int, discount: float) -> int:
    """Format (lille-endian):
       'AKBG' u32 versjon, u32 antall_ord, u32 antall_par, f32 discount
       u64[antall_par]   nøkler (prev<<20 | ord), sortert
       u32[antall_par]   antall
       u32[antall_ord]   n(prev): totalt antall par med dette forrige ordet (før beskjæring)
       f32[antall_ord]   alpha(prev): vekt på ettords-sannsynligheten (backoff)"""
    n_prev = [0] * n_words
    for k, c in big.items():
        n_prev[k >> 20] += c
    kept = sorted((k, c) for k, c in big.items() if c >= min_count)
    kept_sum = [0] * n_words
    kept_types = [0] * n_words
    for k, c in kept:
        p = k >> 20
        kept_sum[p] += c
        kept_types[p] += 1
    alpha = array("f", [0.0] * n_words)
    for p in range(n_words):
        n = n_prev[p]
        alpha[p] = 1.0 if n == 0 else (n - kept_sum[p] + discount * kept_types[p]) / n
    keys = array("Q", (k for k, _ in kept))
    counts = array("I", (c for _, c in kept))
    with open(path, "wb") as f:
        f.write(b"AKBG" + struct.pack("<IIIf", 1, n_words, len(kept), discount))
        keys.tofile(f)
        counts.tofile(f)
        array("I", n_prev).tofile(f)
        alpha.tofile(f)
    return len(kept)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nb", type=Path, required=True)
    ap.add_argument("--en", type=Path, required=True)
    ap.add_argument("--nb-extra", type=Path)
    ap.add_argument("--en-extra", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "data")
    a = ap.parse_args()
    a.out.mkdir(exist_ok=True)

    print("Teller ord (norsk) ...", flush=True)
    nb_uni, nb_cap, nb_mid, nb_n = count_corpus(a.nb)
    print(f"  {nb_n} setninger, {len(nb_uni)} ulike ord")
    print("Teller ord (engelsk) ...", flush=True)
    en_uni, en_cap, en_mid, en_n = count_corpus(a.en)
    print(f"  {en_n} setninger, {len(en_uni)} ulike ord")

    nb_lp = unigram_logp(nb_uni, read_extra(a.nb_extra), min_news=4, min_extra=30, news_weight=0.5)
    en_lp = unigram_logp(en_uni, read_extra(a.en_extra), min_news=4, min_extra=150, news_weight=0.5)

    words = sorted(set(nb_lp) | set(en_lp), key=lambda w: -max(nb_lp.get(w, -99), en_lp.get(w, -99)))
    words = [START] + words
    ids = {w: i for i, w in enumerate(words)}
    if len(words) >= 1 << 20:
        sys.exit("For mange ord for nøkkelformatet")

    with open(a.out / "lexicon.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("# ord\tlogp_nb\tlogp_en\tflagg (N = egennavn: skrives nesten alltid med stor forbokstav)\n")
        for w in words:
            flags = ""
            cap = nb_cap[w] + en_cap[w]
            mid = nb_mid[w] + en_mid[w]
            if mid >= 5 and cap / mid > 0.9:
                flags += "N"
            nb = f"{nb_lp[w]:.3f}" if w in nb_lp else ""
            en = f"{en_lp[w]:.3f}" if w in en_lp else ""
            f.write(f"{w}\t{nb}\t{en}\t{flags}\n")
    print(f"Skrev lexicon.tsv: {len(words)} ord ({len(nb_lp)} norske, {len(en_lp)} engelske)")

    for lang, path, min_c in (("nb", a.nb, 2), ("en", a.en, 2)):
        print(f"Teller ordpar ({lang}) ...", flush=True)
        big = count_bigrams(path, ids)
        n = write_bigrams(a.out / f"bigrams_{lang}.bin", big, len(words), min_c, discount=0.75)
        print(f"  beholdt {n} av {len(big)} ordpar")
        del big


if __name__ == "__main__":
    main()
