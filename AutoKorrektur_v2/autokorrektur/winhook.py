"""
winhook.py - Windows-laget: global tastaturhook (WH_KEYBOARD_LL), tegnoversetting og SendInput.
Bruker bare ctypes, så det trengs ingen pip-pakker.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import threading
import time
from collections import deque

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_MOUSE_DOWN = {0x201, 0x204, 0x207, 0x20B}
WM_QUIT = 0x12
LLKHF_INJECTED = 0x10
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x1, 0x2, 0x4
LLKHF_EXTENDED = 0x01
MAGIC = 0x4B4F5252  # dwExtraInfo på tastene vi selv sender

VK_BACK, VK_TAB, VK_RETURN, VK_ESCAPE, VK_SPACE, VK_CAPITAL = 0x08, 0x09, 0x0D, 0x1B, 0x20, 0x14
MODIFIER_VKS = {0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C}
NAV_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E}   # PgUp/PgDn/End/Home/piler/Delete


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND), ("hwndFocus", wt.HWND),
                ("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND), ("hwndMoveSize", wt.HWND),
                ("hwndCaret", wt.HWND), ("rcCaret", wt.RECT)]


LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
CTRLHANDLER = ctypes.WINFUNCTYPE(wt.BOOL, wt.DWORD)

user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD)
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.UnhookWindowsHookEx.argtypes = (wt.HHOOK,)
user32.CallNextHookEx.argtypes = (wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.CallNextHookEx.restype = LRESULT
user32.GetMessageW.argtypes = (ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowThreadProcessId.argtypes = (wt.HWND, ctypes.POINTER(wt.DWORD))
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.GetKeyboardLayout.argtypes = (wt.DWORD,)
user32.GetKeyboardLayout.restype = wt.HKL
user32.ToUnicodeEx.argtypes = (wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_ubyte), wt.LPWSTR, ctypes.c_int, wt.UINT, wt.HKL)
user32.ToUnicodeEx.restype = ctypes.c_int
user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.argtypes = (ctypes.c_int,)
user32.GetKeyState.restype = ctypes.c_short
user32.SendInput.argtypes = (wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wt.UINT
user32.GetGUIThreadInfo.argtypes = (wt.DWORD, ctypes.POINTER(GUITHREADINFO))
user32.GetGUIThreadInfo.restype = wt.BOOL
user32.GetWindowLongW.argtypes = (wt.HWND, ctypes.c_int)
user32.GetWindowLongW.restype = ctypes.c_long
user32.GetClassNameW.argtypes = (wt.HWND, wt.LPWSTR, ctypes.c_int)
user32.PostThreadMessageW.argtypes = (wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
kernel32.GetModuleHandleW.argtypes = (wt.LPCWSTR,)
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = (wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
kernel32.CloseHandle.argtypes = (wt.HANDLE,)
kernel32.GetCurrentThreadId.restype = wt.DWORD
kernel32.SetConsoleCtrlHandler.argtypes = (CTRLHANDLER, wt.BOOL)
kernel32.CreateMutexW.argtypes = (wt.LPVOID, wt.BOOL, wt.LPCWSTR)
kernel32.CreateMutexW.restype = wt.HANDLE


# ------------------------------------------------------------------ SendInput
def _key(vk: int, scan: int, flags: int) -> INPUT:
    i = INPUT()
    i.type = INPUT_KEYBOARD
    i.ki = KEYBDINPUT(vk, scan, flags, 0, MAGIC)
    return i


def send_input(backspaces: int, text: str) -> None:
    """Sender backspace + tekst i ÉN SendInput-kall. Windows blander ikke andre tastetrykk inn i en slik serie."""
    ev: list[INPUT] = []
    for _ in range(backspaces):
        ev.append(_key(VK_BACK, 0x0E, 0))
        ev.append(_key(VK_BACK, 0x0E, KEYEVENTF_KEYUP))
    data = text.encode("utf-16-le")
    for k in range(0, len(data), 2):
        unit = data[k] | (data[k + 1] << 8)
        ev.append(_key(0, unit, KEYEVENTF_UNICODE))
        ev.append(_key(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    if ev:
        arr = (INPUT * len(ev))(*ev)
        user32.SendInput(len(ev), arr, ctypes.sizeof(INPUT))


def replay_key(vk: int, scan: int, ll_flags: int, down: bool) -> None:
    """Spiller av et tastetrykk vi holdt igjen mens en rettelse ble skrevet inn."""
    f = (KEYEVENTF_EXTENDEDKEY if ll_flags & LLKHF_EXTENDED else 0) | (0 if down else KEYEVENTF_KEYUP)
    arr = (INPUT * 1)(_key(vk, scan, f))
    user32.SendInput(1, arr, ctypes.sizeof(INPUT))


# ------------------------------------------------------------------ vindu / prosess
def _exe_of_pid(pid: int) -> str:
    h = kernel32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wt.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def exe_of_window(hwnd) -> str:
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return _exe_of_pid(pid.value)


def focus_is_password_field() -> bool:
    """Fanger klassiske Win32-passordfelt (ES_PASSWORD). Nettlesere og moderne apper gir ikke denne infoen."""
    try:
        tid = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        if user32.GetGUIThreadInfo(tid, ctypes.byref(info)) and info.hwndFocus:
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(info.hwndFocus, cls, 64)
            if "edit" in cls.value.lower():
                return bool(user32.GetWindowLongW(info.hwndFocus, -16) & 0x20)
    except Exception:
        pass
    return False


# ------------------------------------------------------------------ bakgrunnstråd for innskriving
class Injector:
    """Én tråd som kjører rettejobber og avspillinger i streng rekkefølge.
    Så lenge den har noe å gjøre, holder hooken igjen nye tastetrykk og legger dem i køen."""

    STALL_SECONDS = 1.0

    def __init__(self, log=None, debug=False):
        self.lock = threading.RLock()
        self._cv = threading.Condition(self.lock)
        self._q: deque = deque()
        self._running = False
        self._started = 0.0
        self._worker = None
        self.log = log or (lambda m: None)
        self.debug = debug
        self.held = 0

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="injector").start()

    def busy(self) -> bool:
        return self._running or bool(self._q)

    def stalled(self) -> bool:
        return self._running and time.monotonic() - self._started > self.STALL_SECONDS

    def submit(self, fn) -> None:
        with self._cv:
            self._q.append(fn)
            self._cv.notify()

    def send(self, backspaces: int, text: str) -> None:
        if threading.get_ident() == self._worker:
            self._send_now(backspaces, text)          # fra en jobb: skriv nå, før ventende avspillinger
        else:
            self.submit(lambda: self._send_now(backspaces, text))

    def _send_now(self, backspaces: int, text: str) -> None:
        if self.debug:
            self.log(f"[debug] sender ⌫×{backspaces} + {text!r}")
        send_input(backspaces, text)

    def hold(self, vk: int, scan: int, flags: int, down: bool) -> None:
        self.held += 1
        self.submit(lambda: replay_key(vk, scan, flags, down))

    @staticmethod
    def should_skip() -> bool:
        return focus_is_password_field()

    def _run(self):
        self._worker = threading.get_ident()
        while True:
            with self._cv:
                while not self._q:
                    self._cv.wait()
                fn = self._q.popleft()
                self._running = True
                self._started = time.monotonic()
            try:
                fn()
            except Exception as e:
                self.log(f"feil i bakgrunnsjobb: {e!r}")
            finally:
                with self._cv:
                    self._running = False
                    if self.debug and not self._q and self.held:
                        self.log(f"[debug] spilte av {self.held} holdte tastetrykk")
                        self.held = 0


# ------------------------------------------------------------------ selve hooken
class KeyboardApp:
    _MOD_LR = (0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C)
    _GENERIC = {0x10: 0xA0, 0x11: 0xA2, 0x12: 0xA4}

    def __init__(self, core, io: Injector, blocked_processes, toggle_vk: int, on_toggle=None, log=None):
        self.core = core
        self.io = io
        self.blocked = {p.lower() for p in blocked_processes}
        self.toggle_vk = toggle_vk
        self.on_toggle = on_toggle or (lambda enabled: None)
        self.log = log or (lambda m: None)
        self.caps = bool(user32.GetKeyState(VK_CAPITAL) & 1)
        self.mods: set[int] = set()
        self._sync_mods()
        self.hwnd = None
        self.window_blocked = False
        self.suppress_up: set[int] = set()
        self._kb_hook = self._mouse_hook = None
        self._kb_proc = HOOKPROC(self._keyboard_proc)     # må holdes i live
        self._mouse_proc = HOOKPROC(self._mouse_proc_fn)
        self._ctrl = CTRLHANDLER(self._on_ctrl)
        self.thread_id = 0

    # --------------------------- modifikatorer (egen sporing, fordi holdte taster ikke når Windows' tilstand)
    def _sync_mods(self):
        self.mods = {vk for vk in self._MOD_LR if user32.GetAsyncKeyState(vk) & 0x8000}

    def _track_mod(self, vk: int, down: bool):
        vk = self._GENERIC.get(vk, vk)
        if vk in self._MOD_LR:
            (self.mods.add if down else self.mods.discard)(vk)

    def _shift(self) -> bool:
        return bool(self.mods & {0xA0, 0xA1})

    def _modifier_held(self) -> bool:
        return bool(self.mods & {0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C})

    # --------------------------- oversettelse av tast -> tegn
    def _translate(self, vk: int, scan: int):
        hwnd = user32.GetForegroundWindow()
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        hkl = user32.GetKeyboardLayout(tid)
        state = (ctypes.c_ubyte * 256)()
        if self._shift():
            state[0x10] = 0x80
        if self.caps:
            state[VK_CAPITAL] = 1
        buf = ctypes.create_unicode_buffer(8)
        n = user32.ToUnicodeEx(vk, scan, state, buf, 8, 0x4, hkl)   # 0x4: ikke endre dødtast-tilstand
        if n >= 1:
            ch = buf.value[:n]
            if len(ch) == 1 and ch.isprintable():
                return ch
        return None

    # --------------------------- ett fysisk tastetrykk. Returnerer True = fjern det fra systemet
    def process(self, vk: int, scan: int, flags: int, down: bool) -> bool:
        with self.io.lock:
            holding = self.io.busy() and not self.io.stalled()
            if down and not holding and vk not in MODIFIER_VKS:
                self._sync_mods()
            self._track_mod(vk, down)
            if down:
                suppress = self.key_down(vk, scan)
            else:
                suppress = vk in self.suppress_up
                self.suppress_up.discard(vk)
            if suppress:
                return True
            if holding:                                   # en rettelse er på vei: vent med denne tasten
                self.io.hold(vk, scan, flags, down)
                return True
            return False

    def key_down(self, vk: int, scan: int) -> bool:
        if vk == self.toggle_vk:
            self.core.enabled = not self.core.enabled
            self.core.on_reset(True)
            self.on_toggle(self.core.enabled)
            return False
        if vk == VK_CAPITAL:
            self.caps = not self.caps
            return False
        if vk in MODIFIER_VKS:
            return False

        hwnd = user32.GetForegroundWindow()
        if hwnd != self.hwnd:
            self.hwnd = hwnd
            self.window_blocked = exe_of_window(hwnd) in self.blocked
            self.core.on_reset(True)
        if self.window_blocked or not self.core.enabled:
            return False

        if self._modifier_held() or vk in NAV_VKS or 0x70 <= vk <= 0x87:
            return self.core.on_reset(True)
        if vk == VK_RETURN:
            return self.core.on_enter()
        if vk in (VK_TAB, VK_ESCAPE):
            return self.core.on_reset(False)
        if vk == VK_BACK:
            suppress = self.core.on_backspace()
        elif vk == VK_SPACE:
            suppress = self.core.on_space()
        else:
            suppress = self.core.on_char(self._translate(vk, scan))
        if suppress:
            self.suppress_up.add(vk)
        return suppress

    # --------------------------- hook-prosedyrer (må være raske og aldri kaste feil)
    def _keyboard_proc(self, nCode, wParam, lParam):
        if nCode == 0:
            try:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (kb.flags & LLKHF_INJECTED):
                    down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    if self.process(kb.vkCode, kb.scanCode, kb.flags, down):
                        return 1
            except Exception as e:                       # en feil skal aldri låse tastaturet
                self.log(f"feil i hook: {e!r}")
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    def _mouse_proc_fn(self, nCode, wParam, lParam):
        if nCode == 0 and wParam in WM_MOUSE_DOWN:
            try:
                with self.io.lock:
                    self.core.on_reset(True)
            except Exception:
                pass
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    def _on_ctrl(self, event):                            # Ctrl+C i konsollvinduet
        user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
        return True

    # --------------------------- kjør
    def run(self) -> None:
        self.thread_id = kernel32.GetCurrentThreadId()
        kernel32.SetConsoleCtrlHandler(self._ctrl, True)
        mod = kernel32.GetModuleHandleW(None)
        self._kb_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc, mod, 0)
        if not self._kb_hook:
            raise OSError(f"Kunne ikke installere tastaturhook (feilkode {ctypes.get_last_error()})")
        self._mouse_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc, mod, 0)
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            user32.UnhookWindowsHookEx(self._kb_hook)
            if self._mouse_hook:
                user32.UnhookWindowsHookEx(self._mouse_hook)


def already_running() -> bool:
    kernel32.CreateMutexW(None, False, "Local\\AutoKorrekturPrototype")
    return ctypes.get_last_error() == 183           # ERROR_ALREADY_EXISTS


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False
