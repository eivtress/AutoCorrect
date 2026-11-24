"""
core.py - tilstandsmaskinen som holder styr på hva du skriver (ingen Windows-kode her).

Windows-laget (winhook.py) oversetter hvert tastetrykk til et av kallene under.
Alle on_*-funksjoner returnerer True hvis selve tastetrykket skal fjernes (undertrykkes).

io-objektet må ha:
  .send(backspaces, text)  sender en rettelse (køes bak ventende tastetrykk)
  .submit(fn)              kjører fn i bakgrunnen, i rekkefølge med alt annet som sendes
  .lock                    lås rundt tilstanden her (hooken og bakgrunnsjobben deler den)
  .should_skip()           True i f.eks. passordfelt
"""
from __future__ import annotations

from dataclasses import dataclass

from engine import Engine

PUNCT = ".,!?;:"
SENTENCE_END = ".!?"
SOFT_SEPARATORS = set("-–—()[]{}<>\"«»“”„")     # skiller ord, men gjør ikke ordet "uren"
MAX_WORD = 40


@dataclass
class Undo:
    original: str
    corrected: str
    punct: str


class Core:
    def __init__(self, engine: Engine, io, correct_on_punctuation: bool = True, log=None, on_learn=None):
        self.engine = engine
        self.io = io                       # må ha .send(backspaces, text) og .should_skip() -> bool
        self.punct_on = correct_on_punctuation
        self.log = log or (lambda msg: None)
        self.on_learn = on_learn or (lambda word: None)
        self.enabled = True
        self.buffer: list[str] = []
        self.pending: tuple[str, str] | None = None   # (ord, tegnsetting) skrevet rett før et mellomrom
        self.dirty = False                 # ordet vi skriver nå er upålitelig (tall, URL, piltast ...)
        self.sentence_start = False
        self.after_sentence_punct = False
        self.word_sentence_start = False
        self.undo: Undo | None = None
        self.seq = 0                       # teller tastetrykk; brukes for å vite om noe skjedde etter mellomrom
        self.prefetch = None               # valgfri callback(word) for å forvarme hurtigbufferen

    # ---------------------------------------------------------------- hjelpere
    def reset(self, dirty: bool = False) -> None:
        self.buffer = []
        self.pending = None
        self.dirty = dirty
        self.after_sentence_punct = False

    def _take_undo(self) -> Undo | None:
        self.seq += 1
        u, self.undo = self.undo, None
        return u

    # ---------------------------------------------------------------- hendelser
    def on_reset(self, dirty: bool = True) -> bool:
        """Piltaster, musklikk, snarveier, vindusbytte ..."""
        self._take_undo()
        self.reset(dirty)
        if dirty:
            self.sentence_start = False
        return False

    def on_enter(self) -> bool:
        self._take_undo()
        self.reset(False)
        self.sentence_start = True
        return False

    def on_char(self, ch: str | None) -> bool:
        self._take_undo()
        if ch is None or len(ch) != 1:                  # dødtast eller ukjent tegn
            self.reset(True)
            return False
        if ch.isalpha():
            if not self.buffer:
                self.word_sentence_start = self.sentence_start
                self.sentence_start = False
            if self.pending:                            # "www.google" - ikke et vanlig ord
                self.pending = None
                self.dirty = True
            if len(self.buffer) >= MAX_WORD:
                self.dirty = True
            else:
                self.buffer.append(ch)
            self.after_sentence_punct = False
            if self.prefetch and not self.dirty and len(self.buffer) >= 2:
                self.prefetch("".join(self.buffer))
            return False
        if ch in PUNCT:
            if self.buffer and not self.dirty and self.punct_on:
                self.pending = ("".join(self.buffer), ch)
            else:
                self.pending = None
            self.buffer = []
            self.after_sentence_punct = ch in SENTENCE_END
            return False
        if ch in SOFT_SEPARATORS:
            self.buffer = []
            self.pending = None
            self.after_sentence_punct = False
            return False
        # tall, @, /, \, _, apostrof ... -> hele "ordet" hoppes over
        self.buffer = []
        self.pending = None
        self.dirty = True
        self.after_sentence_punct = False
        return False

    def on_backspace(self) -> bool:
        undo = self._take_undo()
        if self.buffer:
            self.buffer.pop()
            self.pending = None
            return False
        if undo is not None:
            return self._do_undo(undo)
        self.pending = None
        self.dirty = True                               # vi vet ikke lenger hva som står foran markøren
        return False

    def on_space(self) -> bool:
        """Når det finnes et ord å sjekke, holdes det fysiske mellomrommet tilbake. Bakgrunnsjobben
        skriver så enten bare mellomrommet, eller rettelsen + mellomrom. Tastetrykk du gjør i
        mellomtiden holdes igjen av Windows-laget og spilles av etterpå, i samme kø. Dermed kan
        ingenting havne i feil rekkefølge."""
        self._take_undo()
        if self.pending:
            word, punct = self.pending
        else:
            word, punct = "".join(self.buffer), ""
        was_dirty = self.dirty
        starts_sentence = self.word_sentence_start
        after_end = self.after_sentence_punct or (punct in SENTENCE_END and bool(punct))
        self.buffer = []
        self.pending = None
        self.dirty = False
        self.after_sentence_punct = False
        if after_end:
            self.sentence_start = True

        if not word or was_dirty or not self.enabled or self.io.should_skip():
            if word and not was_dirty:
                self.engine.observe(word)
            return False

        seq = self.seq

        def job():
            res = self.engine.correct(word, allow_capitalized=starts_sentence)   # tung del, utenfor låsen
            with self.io.lock:
                if res is None or res.corrected == word:
                    self.io.send(0, " ")
                    self.engine.observe(word)
                    return
                # Ordet + tegnsettingen som står i feltet erstattes; mellomrommet skriver vi selv
                self.io.send(len(word) + len(punct), res.corrected + punct + " ")
                if self.seq == seq:                     # ingen nye tastetrykk siden mellomrom
                    self.undo = Undo(word, res.corrected, punct)
                self.engine.observe(res.corrected)
                self.log(f"{word} → {res.corrected}")

        self.io.submit(job)
        return True

    # ---------------------------------------------------------------- angre
    def _do_undo(self, u: Undo) -> bool:
        """Backspace rett etter en rettelse: gå tilbake til det du faktisk skrev."""
        self.io.send(len(u.corrected) + len(u.punct) + 1, u.original + u.punct)
        if self.engine.note_undo(u.original):
            self.on_learn(u.original)
        if u.punct:
            self.buffer = []
        else:
            self.buffer = list(u.original)
        self.log(f"angret: {u.corrected} → {u.original}")
        return True
