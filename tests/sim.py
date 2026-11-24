"""
sim.py - en simulert Windows-inndatakø, så hele kjeden kan testes uten Windows.

Modellen følger hvordan Windows faktisk gjør det:
  - Alle tastetrykk (fysiske og SendInput) går gjennom ÉN kø, i rekkefølge.
  - SendInput legger hele serien inn samtidig; ingenting annet kommer imellom.
  - For hver hendelse kalles hooken først. Returnerer den True, forsvinner hendelsen.
  - Ellers leveres den til tekstfeltet i programmet.
"""
from __future__ import annotations

import random
import threading
import time
from collections import deque
from pathlib import Path

from autokorrektur.engine import Engine
from autokorrektur.lexicon import Lexicon
from autokorrektur.router import Injector, KeyEvent, KeyRouter, Worker
from autokorrektur.tracker import Tracker

ROOT = Path(__file__).resolve().parent.parent
_LEX = None

VK_BACK, VK_SPACE, VK_RETURN, VK_LEFT = 0x08, 0x20, 0x0D, 0x25
UNICODE = 0x4


def lexicon() -> Lexicon:
    global _LEX
    if _LEX is None:
        _LEX = Lexicon()
        _LEX.load(ROOT / "data")
    return _LEX


# Fiktive tastekoder for tegn: bokstaver får sin vanlige VK, resten får egne koder
_VK: dict[str, int] = {}
_CH: dict[int, str] = {}
for c in "abcdefghijklmnopqrstuvwxyz":
    _VK[c] = ord(c.upper())
for i, c in enumerate("æøå.,!?;:'-0123456789@/()\"éü"):
    _VK[c] = 0xC0 + i if i < 0x1F else 0x92 + i
for c, v in _VK.items():
    _CH[v] = c


def vk_of(ch: str) -> int:
    return {" ": VK_SPACE, "\b": VK_BACK, "\n": VK_RETURN, "←": VK_LEFT}.get(ch) or _VK[ch.lower()]


def translate(vk, scan, shift, caps):
    ch = _CH.get(vk)
    if ch is None:
        return None
    return ch.upper() if (shift != caps) and ch.isalpha() else ch


class Field:
    """Tekstfeltet i programmet du skriver i (markøren er alltid sist)."""
    def __init__(self):
        self.text = ""

    def deliver(self, vk, scan, flags, down, shift):
        if not down:
            return
        if flags & UNICODE:
            self.text += chr(scan)
        elif vk == VK_BACK:
            self.text = self.text[:-1]
        elif vk == VK_SPACE:
            self.text += " "
        elif vk == VK_RETURN:
            self.text += "\n"
        elif vk == VK_LEFT:
            pass
        else:
            ch = translate(vk, scan, shift, False)
            if ch:
                self.text += ch


class SimWindows:
    def __init__(self, engine_delay: float = 0.0, aggressiveness: float = 1.0):
        self.field = Field()
        self.q: deque = deque()
        self.cv = threading.Condition()
        self.shift = False
        self.log: list[str] = []
        self.engine = Engine(lexicon(), aggressiveness)
        if engine_delay:
            real = self.engine.correct

            def slow(*a, **k):
                time.sleep(engine_delay)
                return real(*a, **k)
            self.engine.correct = slow

        sim = self

        class Output:
            def allowed(self):
                return True

            def submit(self, make_edit):
                sim.injector.submit(make_edit)

        self.tracker = Tracker(self.engine, Output(), submit_job=lambda j: self.worker.submit(j),
                               log=self.log.append, prefetch=lambda w: self.worker.prefetch(w))
        self.tracker.known_start = True
        self.injector = Injector(self.tracker.lock, self._send_text, self._send_keys,
                                 log=self.log.append, on_lost=self.tracker.reset)
        self.worker = Worker(self.engine, self.tracker, log=self.log.append)
        self.router = KeyRouter(self.tracker, self.injector, translate,
                                lambda: (1, False), lambda: (self.shift, False))
        self.router.window = 1
        self.injector.start()
        self.worker.start()
        threading.Thread(target=self._rit, daemon=True).start()

    # ---- SendInput
    def _push(self, events):
        with self.cv:
            self.q.extend(events)
            self.cv.notify()
        return True

    def _send_text(self, back, text, extra_for):
        n = 2 * back + 2 * len(text)
        ev, i = [], 0
        for _ in range(back):
            for down in (True, False):
                ev.append((VK_BACK, 0, 0, down, True, extra_for(i, n))); i += 1
        for ch in text:
            for down in (True, False):
                ev.append((0, ord(ch), UNICODE, down, True, extra_for(i, n))); i += 1
        return self._push(ev)

    def _send_keys(self, events, extra_for):
        n = len(events)
        return self._push([(e.vk, e.scan, e.flags, e.down, True, extra_for(i, n)) for i, e in enumerate(events)])

    # ---- "Raw Input Thread": én hendelse om gangen, hook først
    def _rit(self):
        while True:
            with self.cv:
                while not self.q:
                    self.cv.wait()
                vk, scan, flags, down, injected, extra = self.q.popleft()
            ev = KeyEvent(vk, scan, flags, down)
            if self.router.on_key(ev, injected, extra):
                continue
            self.field.deliver(vk, scan, flags, down, self.shift)

    # ---- en person som skriver
    def type(self, text: str, gap=(0.002, 0.012), seed: int = 0):
        rng = random.Random(seed)
        for ch in text:
            vk = vk_of(ch)
            self.shift = ch.isupper()
            self._push([(vk, 0, 0, True, False, 0)])
            time.sleep(rng.uniform(*gap) / 2)
            self._push([(vk, 0, 0, False, False, 0)])
            time.sleep(rng.uniform(*gap) / 2)
        self.shift = False

    def settle(self, timeout: float = 3.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            time.sleep(0.05)
            if self._idle():
                time.sleep(0.15)
                if self._idle():
                    return
        raise TimeoutError("simuleringen ble ikke ferdig")

    def _idle(self) -> bool:
        with self.cv:
            if self.q:
                return False
        with self.tracker.lock:
            return not self.injector.busy() and self.worker.idle()
