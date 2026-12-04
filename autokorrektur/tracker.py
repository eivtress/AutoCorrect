"""
tracker.py - holder styr på teksten du skriver og bestemmer når et ord skal rettes.
Ingen Windows-kode her, så alt kan testes med et simulert tekstfelt.

Viktigste prinsipp (nytt i v3): tastetrykkene dine stoppes ALDRI mens motoren tenker.
Mellomrommet går rett gjennom. Når rettelsen er klar, sletter vi tilbake til ordet og skriver
rettelsen + alt du har rukket å skrive etterpå. Vi vet nøyaktig hva det er, fordi vi har sett
hvert tastetrykk siden ordet startet. Er vi i tvil (piltast, musklikk, ukjent tast), lar vi det være.

Alle metoder kalles med `lock` holdt (hook-tråden og motortråden deler tilstanden).
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

from .lexicon import START

PUNCT = ".,!?;:"
SENTENCE_END = ".!?"
OPENERS = set("([{\"'«“‘-–—")       # tegn som kan stå rett foran et ord
NOT_A_WORD = set("@/\\_#&=+*<>|~^$%€0123456789")
MAX_TEXT = 400
MIN_UNSURE_LEN = 6          # korteste ord med små bokstaver vi retter når vi ikke vet hva som står foran
MAX_LATE = 40               # maks antall tegn skrevet etter ordet før rettelsen kom


@dataclass
class FixJob:
    epoch: int
    start: int              # absolutt posisjon der ordet starter
    word: str
    prev: str | None        # forrige ord (små bokstaver), START, eller None hvis ukjent
    sentence_start: bool
    pair_word: str | None = None       # forrige ord slik det står (for "com eto" -> "come to")
    pair_prev: str | None = None       # ordet før det igjen
    pair_sentence_start: bool = False
    unsure: bool = False               # vet ikke om ordet starter her (første ord etter klikk/vindusbytte)


@dataclass
class LastFix:
    start: int
    original: str
    corrected: str
    text_after: str         # teksten rett etter rettelsen (for å se om backspace kommer "rett etter")


class Tracker:
    def __init__(self, engine, output, submit_job, log=None, on_learn=None, prefetch=None):
        """output.submit(make_edit)    make_edit() -> (backspaces, tekst) | None kalles i det øyeblikket vi sender
           output.allowed() -> bool    False i f.eks. passordfelt, eller når Ctrl holdes nede
           submit_job(job)             sender en FixJob til motortråden"""
        self.engine = engine
        self.output = output
        self.submit_job = submit_job
        self.log = log or (lambda m: None)
        self.on_learn = on_learn or (lambda w: None)
        self.prefetch = prefetch or (lambda w: None)
        self.lock = threading.RLock()
        self.enabled = True
        self.text = ""              # det vi vet står rett foran markøren
        self.base = 0               # absolutt posisjon til text[0]
        self.epoch = 0              # økes hver gang vi mister oversikten
        self.known_start = False    # True: text starter på starten av en linje (etter Enter)
        self.last_fix: LastFix | None = None
        self.corrections = 0

    # ------------------------------------------------------------ hjelpere
    def _append(self, s: str) -> None:
        self.text += s
        if len(self.text) > MAX_TEXT:
            cut = len(self.text) - MAX_TEXT // 2
            self.text = self.text[cut:]
            self.base += cut
            self.known_start = False

    def reset(self, line_start: bool = False) -> None:
        """Vi vet ikke lenger hva som står foran markøren (piltast, musklikk, vindusbytte ...)."""
        self.epoch += 1
        self.base += len(self.text)
        self.text = ""
        self.known_start = line_start
        self.last_fix = None

    def _current_word(self) -> str:
        i = len(self.text)
        while i > 0 and self.text[i - 1].isalpha():
            i -= 1
        return self.text[i:]

    # ------------------------------------------------------------ hendelser fra tastaturet
    def on_char(self, ch: str) -> None:
        self.last_fix = None
        self._append(ch)
        if ch.isalpha():
            w = self._current_word()
            if len(w) >= 2:
                self.prefetch(w)

    def on_enter(self) -> None:
        self.reset(line_start=True)

    def on_backspace(self) -> None:
        fix = self.last_fix
        self.last_fix = None
        if not self.text:
            self.reset()
            return
        undo = fix is not None and self.text == fix.text_after
        self.text = self.text[:-1]
        if undo:
            self._undo(fix)

    def on_space(self) -> None:
        self.last_fix = None
        job = self._word_job() if self.enabled else None
        self._append(" ")
        if job:
            self.submit_job(job)

    # ------------------------------------------------------------ finn ordet som nettopp ble avsluttet
    def _word_job(self) -> FixJob | None:
        t = self.text
        end = len(t)
        while end > 0 and t[end - 1] in PUNCT and len(t) - end < 3:
            end -= 1
        # Faste erstatninger kan inneholde tall og tegn ("mvh2")
        ws = max(t.rfind(" ", 0, end), t.rfind("\t", 0, end)) + 1
        token = t[ws:end]
        if token and token.lower() in self.engine.replacements and (ws > 0 or self.known_start):
            prev, sentence_start = self._context(ws)
            return FixJob(self.epoch, self.base + ws, token, prev, sentence_start)
        start = end
        while start > 0 and (t[start - 1].isalpha() or (t[start - 1] in "'’" and start > 1 and t[start - 2].isalpha())):
            start -= 1
        word = t[start:end]
        if not word or not word[0].isalpha():
            return None
        guessed_start = unsure = False
        if start == 0:
            if not self.known_start:
                # Markøren kan ha stått midt i et ord da vi begynte å følge med (etter klikk/piltast).
                # Et ord som starter med stor bokstav (og ikke er STORE BOKSTAVER) er nesten alltid
                # starten på et nytt ord. Lengre ord med små bokstaver ("prosjketet" først i et tomt
                # chatfelt) rettes også, men bare åpenbare enkeltfeil.
                if word[0].isupper() and not word.isupper():
                    guessed_start = True
                elif word.islower() and len(word) >= MIN_UNSURE_LEN:
                    guessed_start = unsure = True
                else:
                    return None
        elif not (t[start - 1].isspace() or t[start - 1] in OPENERS):
            return None                  # "www.vg", "e-post@x", "abc123"
        # Hele "ordet" fra forrige mellomrom: hopp over URL-er, e-post, filnavn, tall
        ws = max(t.rfind(" ", 0, start), t.rfind("\t", 0, start)) + 1
        token = t[ws:end]
        if any(c in NOT_A_WORD for c in token) or "." in token:
            return None
        if t[end:].count(".") > 1:
            return None                  # "osv..." og lignende
        prev, sentence_start = self._context(start)
        if guessed_start:
            sentence_start = True        # vi vet ikke hva som står foran: behandles strengt som setningsstart
        job = FixJob(self.epoch, self.base + start, word, prev, sentence_start, unsure=unsure)
        # Forrige ord, hvis det står rett foran med ett mellomrom og ingen tegnsetting
        if start >= 2 and t[start - 1] == " " and t[start - 2].isalpha():
            ps = start - 1
            while ps > 0 and t[ps - 1].isalpha():
                ps -= 1
            if (ps > 0 and (t[ps - 1].isspace() or t[ps - 1] in OPENERS)) or (ps == 0 and self.known_start):
                job.pair_word = t[ps:start - 1]
                job.pair_prev, job.pair_sentence_start = self._context(ps)
        return job

    def _context(self, start: int) -> tuple[str | None, bool]:
        t = self.text
        i = start
        while i > 0 and t[i - 1] == " ":
            i -= 1
        if i == 0:
            return (START, True) if self.known_start else (None, False)
        c = t[i - 1]
        if c in SENTENCE_END:
            return START, True
        if c.isalpha():
            j = i
            while j > 0 and (t[j - 1].isalpha() or (t[j - 1] in "'’" and j > 1 and t[j - 2].isalpha())):
                j -= 1
            return t[j:i].lower().replace("’", "'"), False
        return None, False

    # ------------------------------------------------------------ kalles av motortråden når svaret er klart
    def apply_fix(self, job: FixJob, res) -> None:
        with self.lock:
            if res is None or res.corrected == res.original:
                self.engine.observe(job.word)
                return
            if job.epoch != self.epoch:
                return
            self.output.submit(lambda: self._make_fix(job, res))

    def _make_fix(self, job: FixJob, res):
        """Kalles med lock holdt i det øyeblikket rettelsen sendes. Returnerer (backspaces, tekst) eller None."""
        start = job.start - res.back           # res.back > 0: rettelsen omfatter også forrige ord
        original = res.original
        rel = start - self.base
        if (not self.enabled or job.epoch != self.epoch or rel < 0
                or not self.text.startswith(original, rel)):
            return None                   # teksten er endret siden; la det være
        after = self.text[rel + len(original):]
        if not after or after[0].isalpha():
            return None                   # du skrev videre på ordet
        if len(after) > MAX_LATE:
            return None                   # for lenge siden; vi skriver ikke om en hel setning
        if not self.output.allowed():
            return None
        tail = self.text[rel:]
        new_tail = res.corrected + after
        self.text = self.text[:rel] + new_tail
        # Angre gjelder bare hvis ingenting er skrevet etter mellomrommet
        self.last_fix = (LastFix(start, original, res.corrected, self.text)
                         if self._only_punct_space(after) else None)
        self.corrections += 1
        for w in res.corrected.split():
            self.engine.observe(w)
        self.log(f"{original} → {res.corrected}")
        return len(tail), new_tail

    @staticmethod
    def _only_punct_space(after: str) -> bool:
        return after.endswith(" ") and all(c in PUNCT for c in after[:-1])

    # ------------------------------------------------------------ angre (backspace rett etter en rettelse)
    def _undo(self, fix: LastFix) -> None:
        if self.engine.note_undo(fix.original):
            self.on_learn(fix.original)
        epoch = self.epoch
        expect = self.text                           # rettelsen + tegnsetting (mellomrommet er slettet)

        def make():
            rel = fix.start - self.base
            if epoch != self.epoch or self.text != expect or rel < 0 or not self.text.startswith(fix.corrected, rel):
                return None                          # du rakk å skrive noe mer; la det være
            if not self.output.allowed():
                return None
            tail = self.text[rel:]
            new_tail = fix.original + tail[len(fix.corrected):]
            self.text = self.text[:rel] + new_tail
            self.log(f"angret: {fix.corrected} → {fix.original}")
            return len(tail), new_tail

        self.output.submit(make)
