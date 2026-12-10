"""
live_test.py - tester den KJØRENDE AutoKorrektur med ekte tastetrykk, i et eget testvindu.

Kjør (mens appen kjører):
  python tools/live_test.py                       # standardsetninger
  python tools/live_test.py "jeg sp ham i går "   # egen tekst (avslutt med mellomrom)

Verktøyet åpner sitt eget lille vindu og skriver bare dit. Før hvert tastetrykk sjekker det at
testvinduet fortsatt har fokus; mister det fokus (du klikket et annet sted), stopper det med en gang.
Ingen tekst skrives til disk. Les også %APPDATA%/AutoKorrektur/status.json for appens tilstand.
"""
from __future__ import annotations

import ctypes
import sys
import time
import tkinter as tk
from ctypes import wintypes as wt

u = ctypes.WinDLL("user32", use_last_error=True)
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


DEFAULT = [
    ("jeg sp ham i går ", "jeg så ham i går "),
    ("det er ikek bra ", "det er ikke bra "),
    ("vi har en flens og en klammer ", "vi har en flens og en klammer "),
]


class FocusLost(Exception):
    pass


def _key(vk: int, up: bool) -> None:
    i = INPUT(1)
    i.u.ki = KEYBDINPUT(vk, u.MapVirtualKeyW(vk, 0), 2 if up else 0, 0, 0)
    u.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))


def run(cases: list[tuple[str, str | None]]) -> int:
    root = tk.Tk()
    root.title("AutoKorrektur live-test")
    root.attributes("-topmost", True)
    box = tk.Text(root, width=60, height=6, font=("Segoe UI", 12))
    box.pack(padx=8, pady=8)
    root.update()
    hwnd = u.GetParent(root.winfo_id()) or root.winfo_id()

    def pump(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            root.update()
            time.sleep(0.01)

    def guard() -> None:
        fg = u.GetForegroundWindow()
        if fg != hwnd and u.GetAncestor(fg, 2) != hwnd:
            raise FocusLost

    root.focus_force()
    box.focus_set()
    pump(0.8)
    failures = 0
    try:
        for typed, want in cases:
            box.delete("1.0", "end")
            # Enter først: appen vet da at linjen starter her (ingen usikker ordstart)
            for ch in "\r" + typed:
                guard()
                vk = 0x0D if ch == "\r" else u.VkKeyScanW(ord(ch)) & 0xFF
                shift = ch != "\r" and bool(u.VkKeyScanW(ord(ch)) & 0x100)
                if shift:
                    _key(0x10, False)
                _key(vk, False)
                pump(0.02)
                _key(vk, True)
                if shift:
                    _key(0x10, True)
                pump(0.05)
            pump(1.2)
            got = box.get("1.0", "end").lstrip("\n").rstrip("\n")
            ok = want is None or got == want
            failures += not ok
            print(f"{'OK  ' if ok else 'FEIL'} skrev {typed!r:40} fikk {got!r}" + ("" if ok else f"  ventet {want!r}"))
    except FocusLost:
        print("Testvinduet mistet fokus; stoppet uten å skrive mer.")
        failures += 1
    finally:
        root.destroy()
    return failures


if __name__ == "__main__":
    cases = [(t if t.endswith(" ") else t + " ", None) for t in sys.argv[1:]] or DEFAULT
    sys.exit(1 if run(cases) else 0)
