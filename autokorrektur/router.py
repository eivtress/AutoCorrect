"""
router.py - logikken i tastaturhooken, uten Windows-kall (de sendes inn), så den kan testes.

  KeyRouter  får hvert tastetrykk fra hooken og bestemmer hva det betyr for Tracker.
  Injector   skriver rettelser (backspace + tekst) i én atomisk sending.
  Worker     motortråden: forvarmer kandidater mens du skriver og regner ut rettelser.

Rekkefølge-garantien:
  Bare i det korte øyeblikket fra en rettelse er bestemt til Windows har levert den (typisk < 5 ms),
  holdes nye tastetrykk igjen. De spilles av rett etter, i samme rekkefølge. Vi vet at rettelsen
  er levert når hooken selv ser den siste tasten i rettelsen (merket med vårt eget ID-nummer).
  Ingen tastetrykk holdes igjen mens motoren tenker. Det var det som ga doble mellomrom i v2.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass

MAGIC = 0x414B          # "AK" i de øverste bitene av dwExtraInfo på tastetrykk vi sender selv
KIND_FIX, KIND_REPLAY = 1, 2

VK_BACK, VK_TAB, VK_RETURN, VK_ESCAPE, VK_SPACE, VK_CAPITAL = 0x08, 0x09, 0x0D, 0x1B, 0x20, 0x14
VK_SHIFTS = {0x10, 0xA0, 0xA1}
VK_CTRL_ALT_WIN = {0x11, 0x12, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C}
NAV_KEYS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E}   # PgUp PgDn End Home piler Ins Del
NO_EFFECT = {0x13, 0x90, 0x91, 0x2C, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3}  # Pause, NumLock, ScrLk, PrtSc, medietaster


def make_extra(kind: int, batch: int, last: bool) -> int:
    return (MAGIC << 48) | (kind << 40) | ((batch & 0xFFFFFFFF) << 1) | int(last)


def parse_extra(extra: int):
    if (extra >> 48) & 0xFFFF != MAGIC:
        return None
    return (extra >> 40) & 0xFF, (extra >> 1) & 0xFFFFFFFF, bool(extra & 1)


@dataclass
class KeyEvent:
    vk: int
    scan: int
    flags: int
    down: bool


# ====================================================================== Injector
class Injector:
    """Én tråd som sender rettelser og avspillinger, strengt én om gangen."""
    TIMEOUT = 0.6

    def __init__(self, lock, send_text, send_keys, log=None, on_lost=None):
        """send_text(backspaces, text, extra_for) og send_keys(events, extra_for) gjør selve SendInput.
           extra_for(i, n) gir dwExtraInfo for hendelse i av n. De returnerer False ved feil."""
        self.lock = lock
        self._send_text = send_text
        self._send_keys = send_keys
        self.log = log or (lambda m: None)
        self.on_lost = on_lost or (lambda: None)
        self._cv = threading.Condition(lock)
        self._queue: deque = deque()
        self._inflight: int | None = None    # batch-nr vi venter på å se i hooken
        self._next = 1
        self.held: list[KeyEvent] = []
        self.stats = {"fix": 0, "replayed": 0, "timeouts": 0}

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True, name="injector").start()

    def busy(self) -> bool:
        """True = nye tastetrykk må vente (en sending er på vei, eller eldre tastetrykk venter på avspilling)."""
        return self._inflight is not None or bool(self.held) or any(k == "keys" for k, _ in self._queue)

    # -- kalles med lock holdt
    def submit(self, make_edit) -> None:
        """make_edit() kalles med lock holdt i SAMME øyeblikk som vi sender, og returnerer
        (backspaces, tekst) eller None. Slik regnes rettelsen ut fra den teksten som faktisk står der da."""
        self._queue.append(("edit", make_edit))
        self._cv.notify_all()

    def hold(self, ev: KeyEvent) -> None:
        self.held.append(ev)

    def seen_last(self, batch: int) -> None:
        """Hooken så den siste tasten i en sending: den er levert."""
        if batch == self._inflight:
            self._inflight = None
            self._after_batch()
            self._cv.notify_all()

    def _after_batch(self) -> None:
        if self.held:
            evs, self.held = self.held, []
            self.stats["replayed"] += len(evs)
            self._queue.appendleft(("keys", evs))

    # -- tråden
    def _run(self) -> None:
        while True:
            with self._cv:
                while not self._queue or self._inflight is not None:
                    self._cv.wait()
                kind_s, payload = self._queue.popleft()
                if kind_s == "edit":
                    try:
                        edit = payload()
                    except Exception as e:
                        self.log(f"feil ved retting: {e!r}")
                        edit = None
                    if edit is None:
                        continue
                batch = self._next
                self._next += 1
                self._inflight = batch
            kind = KIND_FIX if kind_s == "edit" else KIND_REPLAY

            def extra_for(i: int, n: int, _b=batch, _k=kind) -> int:
                return make_extra(_k, _b, i == n - 1)

            n_events = 0
            try:
                if kind_s == "edit":
                    n_events = 2 * (edit[0] + len(edit[1]))
                    self.stats["fix"] += 1
                    ok = self._send_text(edit[0], edit[1], extra_for)
                else:
                    n_events = len(payload)
                    ok = self._send_keys(payload, extra_for)
            except Exception as e:                 # tråden må aldri dø: da stopper all retting
                self.log(f"feil ved sending: {e!r}")
                ok = False
            with self._cv:
                if not ok:
                    self.log("Windows avviste innskrivingen (vinduet kjører kanskje som administrator)")
                deadline = time.monotonic() + (self.TIMEOUT + 0.004 * n_events if ok else 0)
                while self._inflight == batch:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        self.stats["timeouts"] += 1
                        if ok:
                            self.log("rettelsen ble ikke bekreftet i tide; nullstiller")
                        self._inflight = None
                        self.on_lost()
                        self._after_batch()
                        break
                    self._cv.wait(left)


# ====================================================================== Worker (motortråden)
class Worker:
    def __init__(self, engine, tracker, log=None):
        self.engine = engine
        self.tracker = tracker
        self.log = log or (lambda m: None)
        self._cv = threading.Condition()
        self._jobs: deque = deque()
        self._prefetch: str | None = None
        self.active = False

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True, name="engine").start()

    def submit(self, job) -> None:
        with self._cv:
            self._jobs.append(job)
            self._cv.notify()

    def prefetch(self, word: str) -> None:
        with self._cv:
            self._prefetch = word
            self._cv.notify()

    def _run(self) -> None:
        while True:
            with self._cv:
                while not self._jobs and self._prefetch is None:
                    self._cv.wait()
                job = self._jobs.popleft() if self._jobs else None
                pre = None
                if job is None:
                    pre, self._prefetch = self._prefetch, None
                self.active = job is not None
            try:
                if job is not None:
                    res = self.engine.correct(job.word, job.prev, job.sentence_start, job.unsure)
                    if job.pair_word:              # mellomrom på feil sted? ("com eto" -> "come to")
                        pair = self.engine.correct_pair(job.pair_word, job.word, job.pair_prev,
                                                        job.pair_sentence_start)
                        if pair is not None:
                            res = pair
                    self.tracker.apply_fix(job, res)
                elif pre:
                    self.engine.prefetch(pre)
            except Exception as e:                     # motoren skal aldri ta ned appen
                self.log(f"feil i rettemotoren: {e!r}")
            finally:
                self.active = False

    def idle(self) -> bool:
        return not self._jobs and not self.active


# ====================================================================== KeyRouter
class KeyRouter:
    def __init__(self, tracker, injector: Injector, translate, window_state, modifiers_down,
                 toggle_vk: int = 0x13, on_toggle=None):
        """translate(vk, scan, shift, caps) -> str | None
           window_state() -> (vindus-id, blokkert: bool)    kalles på hvert tastetrykk (må være raskt)
           modifiers_down() -> (shift, ctrl_alt_win)        fysisk holdte modifikatortaster"""
        self.tracker = tracker
        self.inj = injector
        self.translate = translate
        self.window_state = window_state
        self.modifiers_down = modifiers_down
        self.toggle_vk = toggle_vk
        self.on_toggle = on_toggle or (lambda on: None)
        self.caps = False
        self.window = None
        self.blocked = False
        self.last_event = time.monotonic()      # siste tast eller musehendelse hooken så
        self.last_key = time.monotonic()        # siste tast (tastaturhooken kan forsvinne alene)

    def on_key(self, ev: KeyEvent, injected: bool, extra: int) -> bool:
        """Returnerer True hvis tastetrykket skal fjernes fra systemet (bare når det holdes igjen)."""
        self.last_event = self.last_key = time.monotonic()
        with self.tracker.lock:
            tag = parse_extra(extra) if injected else None
            if tag is not None:
                kind, batch, last = tag
                if kind == KIND_REPLAY:
                    self._handle(ev)               # avspilt tastetrykk: behandles som om du nettopp trykket
                if last:
                    self.inj.seen_last(batch)
                return False
            if self.inj.busy():
                self.inj.hold(ev)                  # en rettelse er på vei inn: vent noen millisekunder
                return True
            self._handle(ev)
            return False

    def on_hook_reinstalled(self) -> None:
        """Hooken ble installert på nytt: tastetrykk kan ha gått forbi oss, så vi vet ikke hva som står der."""
        with self.tracker.lock:
            self.tracker.reset()

    def on_mouse_click(self) -> None:
        self.last_event = time.monotonic()
        with self.tracker.lock:
            self.tracker.reset()

    def _handle(self, ev: KeyEvent) -> None:
        if not ev.down:
            return
        vk = ev.vk
        t = self.tracker
        if vk == self.toggle_vk:
            t.enabled = not t.enabled
            t.reset()
            self.on_toggle(t.enabled)
            return
        if vk == VK_CAPITAL:
            self.caps = not self.caps
            return
        if vk in VK_SHIFTS or vk in VK_CTRL_ALT_WIN or vk in NO_EFFECT:
            return
        win, blocked = self.window_state()
        if win != self.window:
            self.window = win
            self.blocked = blocked
            t.reset()
        if self.blocked or not t.enabled:
            return
        shift, cmd = self.modifiers_down()
        if cmd:
            t.reset()                              # Ctrl/Alt/Win-snarvei: vi vet ikke hva som skjedde
            return
        if vk == VK_SPACE:
            t.on_space()
        elif vk == VK_BACK:
            t.on_backspace()
        elif vk == VK_RETURN:
            t.on_enter()
        elif vk in (VK_TAB, VK_ESCAPE) or vk in NAV_KEYS or 0x70 <= vk <= 0x87:
            t.reset()
        else:
            ch = self.translate(vk, ev.scan, shift, self.caps)
            if ch is None:
                t.reset()                          # dødtast (´ ¨ ^) eller ukjent tast
            else:
                t.on_char(ch)
