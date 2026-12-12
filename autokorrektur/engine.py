"""
engine.py - rettemotoren. Ingen Windows-kode, kan testes hvor som helst.

Prinsipp ("noisy channel"): finn ordet du mest sannsynlig MENTE, gitt det du skrev og ordet foran.
  poeng(kandidat) = K * tastefeil_kostnad(skrevet -> kandidat)  -  log P(kandidat | forrige ord)
Lavest poeng vinner.

To situasjoner:
  1. Ordet finnes ikke (f.eks. "jge"): velg beste kandidat hvis den er nær nok.
  2. Ordet finnes, men er sjeldent (f.eks. "sp" fra filmtekster): rett bare hvis en kandidat
     ett tastetrykk unna er MYE mer sannsynlig i sammenhengen (minst ~700x). Slik blir "sp" -> "så",
     mens vanlige ord som "sa", "dem" og "ring" aldri røres.
"""
from __future__ import annotations

import math
import re
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass, field

from .keyboard_model import LETTERS, LOOKALIKE, edits1, sub_cost, typo_cost
from .lexicon import EN, FLOOR, NB, START, Lexicon

K = 7.0                      # hvor mye én tastefeil "koster" i forhold til ordfrekvens
REAL_WORD_PENALTY = 4.5      # hvor sikker vi må være for å endre et ord som finnes (e^4.5 ~ 90x, pluss feilkostnad)
REAL_WORD_MAX_COST = 0.6     # bare billige enkeltfeil (nabotast, ombytte, dobbelttrykk)
COMMON_WORD_LOGP = -12.0     # ord vanligere enn dette endres aldri
SPLIT_COST = 0.7             # glemt mellomrom ("jegliker" -> "jeg liker")
SPLIT_COMMON_LOGP = -6.5     # ... bare når ett av ordene er blant de ~150 vanligste
SHORT_HEAD_MIN_LOGP = -11.5  # kort førsteledd i sammensatte ord ("uke"-plan) må være et vanlig ord
# Endelser for bøyde former (norsk og engelsk), lengste først
SUFFIXES = sorted({
    "ene", "ane", "ene", "er", "en", "et", "a", "e", "t", "s", "ne", "ere", "est", "este", "ende", "ing",
    "ingen", "ingene", "inger", "het", "heten", "else", "elsen", "lig", "lige", "ig", "ige", "isk", "iske",
    "es", "ed", "ers", "ly", "ness", "ment", "ments", "ings", "able", "ism", "ist", "ists", "ity",
}, key=len, reverse=True)
# Forstavelser som kan stå foran nesten hva som helst ("utleid", "uenig", "misforstå")
PREFIXES = {"u", "ut", "av", "inn", "opp", "ned", "om", "til", "for", "mot", "fram", "frem", "bort", "gjen",
            "over", "under", "sam", "mis", "re", "un", "non", "pre", "sub", "anti", "super", "mega", "kjempe"}
SPACE_SHIFT_COST = 0.5       # mellomrom flyttet ett tegn ("com eto" -> "come to")
SPACE_EXTRA_COST = 0.6       # mellomrom midt i et ord ("conclusio n" -> "conclusion")
PAIR_PART_LOGP = -12.5       # begge de nye ordene må være noenlunde vanlige
PAIR_MARGIN = 2.0            # hvor mye bedre det nye ordparet må være
PAIR_BAD_LOGP = -13.5        # ett av ordene er ukjent eller svært sjeldent ("eto"): vanlig margin
PAIR_MARGIN_KNOWN = 7.0      # begge ordene finnes: det nye paret må være ~1000x mer sannsynlig
PROPER_LOWER_PENALTY = 3.0
STRICT_MAX_COST = 1.0        # stor forbokstav først i setningen: maks én hel tastefeil
STRICT_MIN_LOGP = -11.5      # ... og bare til vanlige ord
COMPOUND_PART_LOGP = -14.0   # delene i et sammensatt ord må finnes og ikke være svært sjeldne
COMPOUND_PENALTY = 2.0       # litt dyrere enn å rette til et helt ord som finnes
COMPOUND_FIXED_LOGP = -14.0  # en del som rettes må bli et vanlig ord
COMPOUND_MAX_COST = 1.5   # "sp" med små bokstaver er mye sjeldnere enn "Sp" (Senterpartiet)
STUTTER_COST = 0.5           # stavelse skrevet to ganger ("prosjektetet") regnes som én billig feil
LOOKALIKE_MAX_LOGP = -8.5    # ord som bare mangler æ/ø/å ("pa") kan rettes selv om de er litt vanlige
LOOKALIKE_RATIO = 4.0        # ... hvis alternativet er minst e^4 ~ 55x mer sannsynlig i sammenhengen


def _single_slip(typed: str, word: str) -> bool:
    """Én enkelt slurvefeil: én bokstav for mye/for lite, to naboer byttet om, eller nabotast.
    Brukes for ord med stor forbokstav, så navn som "Tressel" (e->u) og "Aila" (to bytter) får stå."""
    a, b = typed, word
    if len(a) == len(b) + 1:
        return any(a[:i] + a[i + 1:] == b for i in range(len(a)))
    if len(b) == len(a) + 1:
        return any(b[:i] + b[i + 1:] == a for i in range(len(b)))
    if len(a) != len(b):
        return False
    diff = [i for i in range(len(a)) if a[i] != b[i]]
    if len(diff) == 1:
        return sub_cost(a[diff[0]], b[diff[0]]) < 1.0
    return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]


def _deletes_transposes(w: str) -> set[str]:
    out = {w[:i] + w[i + 1:] for i in range(len(w))}
    out |= {w[:i] + w[i + 1] + w[i] + w[i + 2:] for i in range(len(w) - 1)}
    out.discard(w)
    return out


def _stutter_fixes(w: str) -> set[str]:
    """En stavelse skrevet to ganger: "prosjektetet" -> "prosjektet", "ttiltil" -> "til"."""
    out = set()
    for k in (2, 3):
        for i in range(len(w) - 2 * k + 1):
            if w[i:i + k] == w[i + k:i + 2 * k]:
                out.add(w[:i + k] + w[i + 2 * k:])
    return out


def _only_lookalikes(a: str, b: str) -> bool:
    return all(x == y or (x, y) in LOOKALIKE for x, y in zip(a, b))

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
# Også vanlige ord ("id", "lets", norsk "hes"): rettes bare når du tydelig skriver engelsk.
CONTRACTIONS_EN = {"id": "I'd", "hes": "he's", "lets": "let's"}
# Norske ord på én bokstav
ONE_LETTER = {NB: {"i", "å", "e", "o"}, EN: {"a", "i"}}


@dataclass
class Correction:
    original: str
    corrected: str
    reason: str = ""
    score: float = 0.0
    alternatives: list[tuple[str, float]] = field(default_factory=list)
    back: int = 0            # rettelsen starter så mange tegn FØR ordet (brukes når forrige ord også endres)


class Engine:
    def __init__(self, lexicon: Lexicon, aggressiveness: float = 1.0, prefer: str = NB):
        self.lex = lexicon
        self.scale = max(0.3, min(2.0, aggressiveness))
        self.ignore: set[str] = set()                # aldri rett disse (brukerord, lærte ord)
        self.session_ignore: set[str] = set()        # angret i denne økten
        self.replacements: dict[str, str] = {}       # faste erstatninger
        self.undo_counts: dict[str, int] = {}
        self._lang_votes: deque[float] = deque(maxlen=8)
        self._prior = 1.0 if prefer == NB else -1.0
        self._cache: OrderedDict[str, tuple[tuple[str, float], ...]] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._part_cache: dict = {}
        self._valid_cache: dict = {}

    # ------------------------------------------------------------ språk
    def p_nb(self) -> float:
        x = self._prior + sum(self._lang_votes)
        return 1.0 / (1.0 + math.exp(-x))

    def observe(self, word: str) -> None:
        """Kalles for hvert ferdig ord, så motoren vet om du skriver norsk eller engelsk."""
        w = word.lower()
        a, b = self.lex.logp(w, NB), self.lex.logp(w, EN)
        if a <= FLOOR and b <= FLOOR:
            return
        self._lang_votes.append(max(-3.0, min(3.0, a - b)))

    def reset_language(self) -> None:
        self._lang_votes.clear()

    def is_english(self) -> bool:
        return self.p_nb() < 0.2

    def logp(self, w: str, prev: str | None) -> float:
        """log P(w | prev), blandet etter hvor sannsynlig det er at du skriver norsk/engelsk."""
        p = self.p_nb()
        a = self.lex.logp_given(w, prev, NB)
        b = self.lex.logp_given(w, prev, EN)
        m = max(a, b)
        return m + math.log(p * math.exp(a - m) + (1 - p) * math.exp(b - m))

    # ------------------------------------------------------------ kandidater
    def candidates(self, w: str) -> tuple[tuple[str, float], ...]:
        """Ord som ligger nær w (opptil to feil), med tastefeil-kostnad. Hurtigbufret."""
        with self._cache_lock:
            hit = self._cache.get(w)
            if hit is not None:
                self._cache.move_to_end(w)
                return hit
        lex = self.lex
        found: set[str] = set()
        counted = lex.counted                  # to feil: bare ord vi har telt (ordbøkene er tregere)
        e1 = edits1(w, True)
        found.update(c for c in e1 if c in lex)      # én feil: også ordbøkene
        if len(w) <= 13:
            # To feil: (a) to sannsynlige feil, (b) én hvilken som helst feil + en ekstra/byttet bokstav,
            # (c) en ekstra bokstav + én hvilken som helst feil. Dekker "cocluision" -> "conclusion"
            # (manglende n + ekstra i) uten å prøve alle 600 x 600 kombinasjoner.
            for x in edits1(w, False) if len(w) > 3 else e1:
                for y in edits1(x, False):
                    if counted(y):
                        found.add(y)
            if len(w) > 3:
                for x in e1:
                    for y in _deletes_transposes(x):
                        if counted(y):
                            found.add(y)
                for x in _deletes_transposes(w):
                    for y in edits1(x, True):
                        if counted(y):
                            found.add(y)
        found.discard(w)
        stutter = {c for c in _stutter_fixes(w) if c in lex and c != w}
        found |= stutter
        out = []
        for c in found:
            cost = typo_cost(w, c)
            if c in stutter:
                cost = min(cost, STUTTER_COST)
            if cost <= 2.2:
                out.append((c, cost))
        res = tuple(out)
        with self._cache_lock:
            self._cache[w] = res
            if len(self._cache) > 5000:
                self._cache.popitem(last=False)
        return res

    def prefetch(self, w: str) -> None:
        w = w.lower()
        if 2 <= len(w) <= 30 and set(w) <= LETTERS:
            self.candidates(w)

    def _max_cost(self, n: int) -> float:
        base = {2: 0.5, 3: 0.9, 4: 1.2}.get(n, 1.5 if n <= 6 else 1.9)
        return base * self.scale

    # ------------------------------------------------------------ hovedfunksjon
    def correct(self, typed: str, prev: str | None = None, sentence_start: bool = False,
                unsure: bool = False) -> Correction | None:
        """typed: ordet slik det står. prev: forrige ord (små bokstaver), START etter punktum, None hvis ukjent.
        unsure: vi vet ikke om dette er et helt ord (første ord etter klikk/vindusbytte). Da rettes bare
        åpenbare enkeltfeil til vanlige ord, og ord som finnes får alltid stå."""
        n = len(typed)
        low = typed.lower()
        if n == 0 or n > 30:
            return None
        if low in self.replacements:                                 # kan inneholde tall: "mvh2"
            return Correction(typed, self.replacements[low], "fast erstatning")
        if n == 1:
            if low == "i" and typed == "i" and self.is_english():
                return Correction(typed, "I", "engelsk I")
            return None
        if not set(low) <= LETTERS:
            return None                                              # apostrof, tall osv.

        # ---- store og små bokstaver
        if typed.isupper():
            return None                                              # IFC, NATO, BIM
        case_fix = (bool(re.fullmatch(r"[A-ZÆØÅ]{2}[a-zæøå]{2,}", typed))   # "HAllo" -> "Hallo"
                    and low in self.lex and low not in self.lex.proper)
        if case_fix or typed == low.capitalize():
            case = "title"
        elif typed == low:
            case = "lower"
        else:
            return None                                              # camelCase, iPhone

        def finish(word: str, reason: str, score: float = 0.0, alts=None) -> Correction:
            if case == "title" and word[:1].islower():
                word = word[:1].upper() + word[1:]
            return Correction(typed, word, reason, score, alts or [])

        if low in self.ignore:
            return finish(low, "store bokstaver") if case_fix else None
        if low in CONTRACTIONS:
            return finish(CONTRACTIONS[low], "sammentrekning")
        if low in CONTRACTIONS_EN and self.is_english():
            return finish(CONTRACTIONS_EN[low], "sammentrekning")

        if case == "title" and not case_fix and not sentence_start:
            # Stor forbokstav midt i setningen: trolig et navn. Bare åpenbare feil i kjente ord.
            if low in self.lex:
                return None
            return None

        if low in self.lex:
            if case_fix:
                return finish(low, "store bokstaver")
            if unsure:
                return None
            return self._real_word(typed, low, prev, finish)

        return self._unknown_word(typed, low, prev, finish, strict=(case == "title" or unsure), unsure=unsure)

    # ------------------------------------------------------------ gyldige ord som ikke står i ordlisten
    def _best_logp(self, w: str) -> float:
        return max(self.lex.logp(w, NB), self.lex.logp(w, EN))

    def _known(self, w: str, min_logp: float = -15.0) -> bool:
        return w in self.lex and self._best_logp(w) > min_logp

    def _inflected(self, w: str) -> bool:
        """Bøyd form av et kjent ord: "tendensiøst", "fiskeren", "captivates"."""
        for suf in SUFFIXES:
            if len(w) - len(suf) >= 4 and w.endswith(suf) and self._known(w[:-len(suf)], -13.0):
                return True
        return False

    def _short_head(self, a: str) -> bool:
        """Et kort ord (3 bokstaver) som kan stå først i et sammensatt ord: "uke" i "ukeplan", "bil" i
        "bilvei". Småord som "jeg" og "det" er for vanlige: "jegliker" er glemt mellomrom, ikke ett ord."""
        return len(a) == 3 and SPLIT_COMMON_LOGP > self._best_logp(a) > SHORT_HEAD_MIN_LOGP

    def plausible_new_word(self, w: str) -> bool:
        """Sammensatt eller bøyd ord som er riktig skrevet selv om det ikke står i ordlisten.
        Norsk har uendelig mange sammensetninger ("lærerstreik", "klatretrening")."""
        if self._inflected(w):
            return True
        n = len(w)
        for i in range(2, n - 3):
            a, b = w[:i], w[i:]
            if len(a) < 4 and a not in PREFIXES and not self._short_head(a):
                continue
            if not (self._known(b, -13.0) or (len(b) >= 6 and self._inflected(b))):
                continue
            if a in PREFIXES or self._known(a, -13.0):
                return True
            if len(a) >= 5 and a[-1] in "se" and self._known(a[:-1], -13.0):   # binde-s / binde-e
                return True
        return False

    # ------------------------------------------------------------ ord som ikke finnes
    def _unknown_word(self, typed, low, prev, finish, strict: bool, unsure: bool = False):
        if len(low) >= 7:
            # Ser det ut som et riktig sammensatt/bøyd ord, lar vi det være - med mindre det finnes
            # et vanlig ord bare én billig tastefeil unna ("skufffet" -> "skuffet").
            cheap = any(cost <= 0.5 and self._best_logp(c) > -12 for c, cost in self.candidates(low))
            if not cheap and self.plausible_new_word(low):
                return None
        maxc = self._max_cost(len(low))
        if strict:
            # Stor forbokstav først i setningen: kan være et navn. Rett bare til et VANLIG ord som ikke
            # er et navn, og bare med én tastefeil ("Angåendem" -> "Angående", men "Aila" får stå).
            maxc = min(maxc, STRICT_MAX_COST)
        scored = []
        for c, cost in self.candidates(low):
            if cost > maxc:
                continue
            if strict and (c in self.lex.proper or self._best_logp(c) < STRICT_MIN_LOGP
                           or not (_single_slip(low, c) or c in _stutter_fixes(low))
                           or (len(c) < 4 and sorted(c) != sorted(low))):   # korte ord: bare ombytte ("Jge")
                continue
            if unsure and (c[:2] != low[:2] or abs(len(c) - len(low)) > 1):
                continue                            # kan være slutten av et ord: starten må stemme
            s = K * cost - self.logp(c, prev)
            scored.append((s, c))
        scored.sort()

        best = scored[0] if scored else None
        split = self._split(low, prev) if len(low) >= 5 and not unsure else None
        if split and (best is None or split[0] < best[0]):
            return finish(split[1], "manglende mellomrom", split[0])
        if best is None and not strict:
            comp = self._compound_fix(low, maxc)    # "frisjonskjraften" -> "friksjonskraften"
            if comp:
                return finish(comp[1], "skrivefeil i sammensatt ord", comp[0])
        if best is None:
            return None
        word = best[1]
        if word in CONTRACTIONS:
            word = CONTRACTIONS[word]
        return finish(word, "ukjent ord", best[0], [(c, s) for s, c in scored[:4]])

    # ------------------------------------------------------------ skrivefeil inne i sammensatte ord
    def _part_options(self, seg: str, min_logp: float) -> list[tuple[str, float]]:
        """Riktige versjoner av en del av et sammensatt ord: delen selv (kostnad 0) eller ord én feil unna."""
        hit = self._part_cache.get((seg, min_logp))
        if hit is not None:
            return hit
        out = []
        if self._known(seg, min_logp):
            out.append((seg, 0.0))
        if len(seg) >= 3:
            for c in edits1(seg, True):
                if c in self.lex and self._best_logp(c) > min_logp and c not in self.lex.proper:
                    cost = typo_cost(seg, c)
                    if cost <= 1.0:
                        out.append((c, cost))
        out.sort(key=lambda x: (x[1], -self._best_logp(x[0])))
        out = out[:4]
        if len(self._part_cache) > 20000:
            self._part_cache.clear()
        self._part_cache[(seg, min_logp)] = out
        return out

    def _valid_compound(self, w: str, depth: int = 3) -> bool:
        """Kan ordet bygges av kjente ord (opptil tre ledd, med binde-s/-e)? "varmepumpeteknikk", "kneoperasjon"."""
        key = (w, depth)
        hit = self._valid_cache.get(key)
        if hit is not None:
            return hit
        ok = False
        for i in range(2, len(w) - 2):
            a, b = w[:i], w[i:]
            if len(a) < 3 and a not in PREFIXES:
                continue
            b_ok = (self._known(b, COMPOUND_PART_LOGP) or (len(b) >= 5 and self._inflected(b))
                    or (depth > 1 and len(b) >= 6 and self._valid_compound(b, depth - 1)))
            if not b_ok:
                continue
            cores = [a] + ([a[:-1]] if len(a) >= 5 and a[-1] in "se" else [])
            if any(c in PREFIXES or self._known(c, COMPOUND_PART_LOGP)
                   or (depth > 1 and len(c) >= 6 and self._valid_compound(c, depth - 1)) for c in cores):
                ok = True
                break
        if len(self._valid_cache) > 20000:
            self._valid_cache.clear()
        self._valid_cache[key] = ok
        return ok

    def _compound_fix(self, w: str, maxc: float):
        """Del ordet i to og rett hver del for seg. Første del kan ha binde-s/-e ("friksjon-s-kraften")."""
        n = len(w)
        if n < 8 or n > 30 or self.p_nb() < 0.5 or self._valid_compound(w):
            return None                      # bare norsk: engelsk setter ikke sammen ord på denne måten
        best = None
        def ok_change(seg, fixed, cost, core):
            # en del som endres må være én enkel slurvefeil og bli et vanlig ord
            return cost == 0 or (_single_slip(seg, fixed) and self._best_logp(core) > COMPOUND_FIXED_LOGP)

        for i in range(4, n - 3):
            a, b = w[:i], w[i:]
            firsts = [(x, c, a, x) for x, c in self._part_options(a, COMPOUND_PART_LOGP)]
            if len(a) >= 5 and a[-1] in "se":
                firsts += [(x + a[-1], c, a[:-1], x) for x, c in self._part_options(a[:-1], COMPOUND_PART_LOGP)]
            firsts = [f for f in firsts if len(f[3]) >= 4 and ok_change(f[2], f[3], f[1], f[3])]
            if not firsts:
                continue
            seconds = [(x, c) for x, c in self._part_options(b, COMPOUND_PART_LOGP)
                       if len(x) >= 4 and ok_change(b, x, c, x)]
            for fa, ca, _seg, _core in firsts:
                for fb, cb in seconds:
                    cost = ca + cb
                    if cost == 0 or cost > min(maxc, COMPOUND_MAX_COST):
                        continue
                    core = fa[:-1] if fa not in self.lex else fa
                    s = K * cost - 0.5 * (self._best_logp(core) + self._best_logp(fb)) + COMPOUND_PENALTY
                    if best is None or s < best[0]:
                        best = (s, fa + fb)
        return best

    def _split(self, low, prev):
        best = None
        for i in range(1, len(low)):
            a, b = low[:i], low[i:]
            if len(a) == 1 and a not in ONE_LETTER[NB] | ONE_LETTER[EN]:
                continue
            if len(b) < 2 or a not in self.lex or b not in self.lex:
                continue
            la, lb = self.logp(a, prev), self.logp(b, a)
            if la < -12 or self.logp(b, None) < -12:
                continue
            # Bare når ett av ordene er et svært vanlig småord ("jeg", "det", "the"). Ellers er det
            # trolig et riktig sammensatt ord, og å dele det ville vært særskriving.
            if max(self._best_logp(a), self._best_logp(b)) < SPLIT_COMMON_LOGP:
                continue
            s = K * SPLIT_COST - la - lb
            if best is None or s < best[0]:
                best = (s, f"{a} {b}")
        return best

    # ------------------------------------------------------------ ord som finnes, men trolig er feil
    def _real_word(self, typed, low, prev, finish):
        # Ordet vurderes i sitt beste språk: et engelsk ord midt i norsk tekst er ikke en skrivefeil.
        here = max(self.lex.logp_given(low, prev, NB), self.lex.logp_given(low, prev, EN))
        uni = self._best_logp(low)
        if low in self.lex.proper and typed == low:
            # Ord som nesten bare skrives med stor forbokstav (Sp, NRK, Ap) er sjeldne med små bokstaver
            here -= PROPER_LOWER_PENALTY
            uni -= PROPER_LOWER_PENALTY
        penalty = REAL_WORD_PENALTY / self.scale
        best = None
        for c, cost in self.candidates(low):
            if len(c) < 2 or cost > REAL_WORD_MAX_COST:
                continue
            gain_lp = self.logp(c, prev) - here
            if uni <= COMMON_WORD_LOGP:
                gain = gain_lp - K * cost - penalty
            elif uni <= LOOKALIKE_MAX_LOGP and len(c) == len(low) and _only_lookalikes(low, c):
                gain = gain_lp - LOOKALIKE_RATIO / self.scale       # "pa" -> "på", "na" -> "nå"
            else:
                continue
            if gain > 0 and (best is None or gain > best[0]):
                best = (gain, c)
        if best is None:
            return None
        return finish(best[1], "sjeldent ord, mye mer sannsynlig alternativ", -best[0])

    # ------------------------------------------------------------ mellomrom på feil sted
    def correct_pair(self, p: str, w: str, ctx: str | None, sentence_start: bool = False) -> Correction | None:
        """Forrige ord p + dette ordet w, når mellomrommet trolig havnet feil:
        "com eto" -> "come to", "conclusio n" -> "conclusion", "th e" -> "the"."""
        if not (p.isalpha() and w.isalpha()) or not (w.islower() and (p.islower() or p == p.capitalize())):
            return None
        if p != p.lower() and not sentence_start:
            return None                                   # stor forbokstav midt i setningen: trolig et navn
        lp, lw = p.lower(), w.lower()
        if lp in self.ignore or lw in self.ignore:
            return None

        def bad(x: str) -> bool:
            return x not in self.lex or self._best_logp(x) < PAIR_BAD_LOGP
        # To kjente ord ("ha nikke"): bare hvis det nye paret er overveldende mer sannsynlig ("han ikke")
        margin = PAIR_MARGIN if (bad(lp) or bad(lw)) else PAIR_MARGIN_KNOWN

        # Slik det står nå (med den beste enkeltrettelsen av w, hvis det finnes en)
        here_w = -self.logp(lw, lp)
        if lw not in self.lex or bad(lw):
            maxc = self._max_cost(len(lw))
            for c, cost in self.candidates(lw):
                if cost <= maxc:
                    here_w = min(here_w, K * cost - self.logp(c, lp))
        s_orig = -self.logp(lp, ctx) + here_w

        s = lp + lw
        n = len(lp)
        best = None

        def ok_part(x: str) -> bool:
            if len(x) == 1:
                return x in ONE_LETTER[NB] | ONE_LETTER[EN]
            return x in self.lex and self._best_logp(x) > PAIR_PART_LOGP and x not in self.lex.proper

        for k in (n - 2, n - 1, n + 1, n + 2):
            if 1 <= k < len(s):
                a, b = s[:k], s[k:]
                if ok_part(a) and ok_part(b):
                    sc = K * SPACE_SHIFT_COST * abs(k - n) - self.logp(a, ctx) - self.logp(b, a)
                    if best is None or sc < best[0]:
                        best = (sc, f"{a} {b}")
        if s in self.lex and self._best_logp(s) > PAIR_PART_LOGP:          # mellomrom midt i et ord
            sc = K * SPACE_EXTRA_COST - self.logp(s, ctx)
            if best is None or sc < best[0]:
                best = (sc, s)
        if best is None or best[0] + margin / self.scale >= s_orig:
            return None
        out = best[1]
        if p != lp:
            out = out[:1].upper() + out[1:]
        return Correction(f"{p} {w}", out, "mellomrom på feil sted", best[0], back=len(p) + 1)

    # ------------------------------------------------------------ læring
    def note_undo(self, word: str) -> bool:
        """Brukeren angret en rettelse. True = ordet bør lagres permanent."""
        w = word.lower()
        self.ignore.add(w)
        self.session_ignore.add(w)
        self.undo_counts[w] = self.undo_counts.get(w, 0) + 1
        return self.undo_counts[w] >= 2


def load_word_file(path) -> set[str]:
    out = set()
    try:
        for line in open(path, encoding="utf-8-sig"):
            line = line.strip().lower()
            if line and not line.startswith("#"):
                out.add(line)
    except FileNotFoundError:
        pass
    return out


def load_replacements(path) -> dict[str, str]:
    out = {}
    try:
        for line in open(path, encoding="utf-8-sig"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                a, b = line.split("=", 1)
                out[a.strip().lower()] = b.strip()
    except FileNotFoundError:
        pass
    return out


__all__ = ["Engine", "Correction", "START", "load_word_file", "load_replacements"]
