"""Simulerer Windows-hooken (uten Windows) med treg retting og rask skriving,
for å sjekke at holdte tastetrykk havner i riktig rekkefølge."""
import ctypes, threading, time
from unittest.mock import MagicMock
ctypes.WinDLL = lambda *a, **k: MagicMock()
ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE
import winhook
from core import Core
from selftest import make_engine

winhook.user32.GetAsyncKeyState.return_value = 0
winhook.user32.GetKeyState.return_value = 0
winhook.exe_of_window = lambda hwnd: "notepad.exe"
winhook.focus_is_password_field = lambda: False

class App:                                       # simulert tekstfelt i et program
    def __init__(self): self.text = ""; self.lock = threading.Lock()
    def key(self, ch):
        with self.lock:
            if ch == "\b": self.text = self.text[:-1]
            else: self.text += ch
    def send(self, back, text):
        with self.lock: self.text = self.text[:len(self.text) - back] + text

field = App()
VK = {}
def vk_of(ch):
    if ch == " ": return 0x20
    if ch == "\b": return 0x08
    if ch.isalpha() and ch.isascii(): return ord(ch.upper())
    return VK.setdefault(ch, 0xC0 + len(VK))
CH = {}
def char_of(vk):
    for c, v in list(VK.items()):
        if v == vk: return c
    return chr(vk).lower() if 0x41 <= vk <= 0x5A else None

winhook.send_input = field.send
def replay(vk, scan, flags, down):
    if down: field.key({0x20: " ", 0x08: "\b"}.get(vk) or char_of(vk))
winhook.replay_key = replay

eng = make_engine()
slow = eng.correct
def slow_correct(*a, **k):
    time.sleep(0.06)                             # som et oppslag som ikke er i hurtigbufferen
    return slow(*a, **k)
eng.correct = slow_correct

inj = winhook.Injector()
inj.start()
core = Core(eng, inj); core.sentence_start = True
app = winhook.KeyboardApp(core, inj, [], 19)
app._translate = lambda vk, scan: char_of(vk)
app.hwnd = winhook.user32.GetForegroundWindow()   # vinduet har allerede fokus

def type_fast(text, gap=0.004):
    for ch in text:
        vk = vk_of(ch)
        if not app.process(vk, 0, 0, True):
            field.key(ch)
        app.process(vk, 0, 0, False)
        time.sleep(gap)
    for _ in range(200):
        if not inj.busy(): break
        time.sleep(0.01)

def check(name, want):
    got = field.text
    print(("OK   " if got == want else "FEIL ") + f"{name}: {got!r}" + ("" if got == want else f"  (ventet {want!r})"))

type_fast("jge liker kaffe og eg skal til byem nå ")
check("rask skriving mens rettelser pågår", "jeg liker kaffe og eg skal til byen nå ")   # "eg" er gyldig (nynorsk)
field.text = ""; eng.recent.clear()
type_fast("thats what youre saying, it doesnt work ")
check("apostrofer under rask skriving", "that's what you're saying, it doesn't work ")
field.text = ""
type_fast("teh ")
time.sleep(0.2)
type_fast("\b")
check("angre etter rettelse", "teh")
field.text = ""
type_fast("dette er en lnag setning med mnage feil som skirves veldig fort ", gap=0.002)
check("veldig rask skriving, mange rettelser", "dette er en lang setning med mange feil som skrives veldig fort ")
