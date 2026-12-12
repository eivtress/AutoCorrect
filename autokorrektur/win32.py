"""
win32.py - alt som snakker direkte med Windows (ctypes, ingen pip-pakker).
  - global tastatur- og musehook (WH_KEYBOARD_LL / WH_MOUSE_LL)
  - oversetting fra tast til tegn etter ditt tastaturoppsett
  - SendInput for rettelser og avspilling
  - info om forgrunnsvinduet (program, administrator, passordfelt)
  - vakthund som installerer hooken på nytt hvis Windows har fjernet den
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import threading
import time

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_SYSKEYDOWN = 0x100, 0x104
WM_MOUSE_DOWN = {0x201, 0x204, 0x207, 0x20B}
WM_QUIT, WM_APP = 0x12, 0x8000
WM_REINSTALL = WM_APP + 1
LLKHF_EXTENDED, LLKHF_INJECTED = 0x01, 0x10
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x1, 0x2, 0x4
VK_BACK, VK_SHIFT, VK_CAPITAL, VK_PACKET = 0x08, 0x10, 0x14, 0xE7
VK_LSHIFT, VK_RSHIFT = 0xA0, 0xA1
CMD_KEYS = (0x11, 0x12, 0x5B, 0x5C)          # Ctrl, Alt, venstre/høyre Windows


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


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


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
user32.VkKeyScanExW.argtypes = (wt.WCHAR, wt.HKL)
user32.VkKeyScanExW.restype = ctypes.c_short
user32.MapVirtualKeyExW.argtypes = (wt.UINT, wt.UINT, wt.HKL)
user32.MapVirtualKeyExW.restype = wt.UINT
user32.SendInput.argtypes = (wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wt.UINT
user32.GetGUIThreadInfo.argtypes = (wt.DWORD, ctypes.POINTER(GUITHREADINFO))
user32.GetGUIThreadInfo.restype = wt.BOOL
user32.GetWindowLongW.argtypes = (wt.HWND, ctypes.c_int)
user32.GetWindowLongW.restype = ctypes.c_long
user32.GetClassNameW.argtypes = (wt.HWND, wt.LPWSTR, ctypes.c_int)
user32.PostThreadMessageW.argtypes = (wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.TranslateMessage.argtypes = (ctypes.POINTER(wt.MSG),)
user32.DispatchMessageW.argtypes = (ctypes.POINTER(wt.MSG),)
user32.DispatchMessageW.restype = ctypes.c_ssize_t
user32.GetLastInputInfo.argtypes = (ctypes.POINTER(LASTINPUTINFO),)
user32.GetLastInputInfo.restype = wt.BOOL
kernel32.GetModuleHandleW.argtypes = (wt.LPCWSTR,)
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = (wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
kernel32.CloseHandle.argtypes = (wt.HANDLE,)
kernel32.GetCurrentThreadId.restype = wt.DWORD
kernel32.GetTickCount.restype = wt.DWORD
kernel32.SetConsoleCtrlHandler.argtypes = (CTRLHANDLER, wt.BOOL)
kernel32.CreateMutexW.argtypes = (wt.LPVOID, wt.BOOL, wt.LPCWSTR)
kernel32.CreateMutexW.restype = wt.HANDLE
advapi32.OpenProcessToken.argtypes = (wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE))
advapi32.OpenProcessToken.restype = wt.BOOL
advapi32.GetTokenInformation.argtypes = (wt.HANDLE, ctypes.c_int, wt.LPVOID, wt.DWORD, ctypes.POINTER(wt.DWORD))
advapi32.GetTokenInformation.restype = wt.BOOL


# ---------------------------------------------------------------------------- SendInput
def _ki(vk: int, scan: int, flags: int, extra: int) -> INPUT:
    i = INPUT()
    i.type = INPUT_KEYBOARD
    i.ki = KEYBDINPUT(vk, scan, flags, 0, extra)
    return i


def _send(events: list[INPUT]) -> bool:
    if not events:
        return True
    arr = (INPUT * len(events))(*events)
    return user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) == len(events)


def _plan_text(backspaces: int, text: str) -> list:
    """Gjør teksten om til vanlige tastetrykk (som om du skrev selv), etter forgrunnsvinduets
    tastaturoppsett. Bare tegn som ikke finnes på tastaturet uten AltGr sendes som unicode.

    Hvorfor ikke bare unicode (KEYEVENTF_UNICODE)? Notisblokk i Windows 11 og andre nye apper
    leser tegnet fra den SISTE unicode-hendelsen når flere kommer raskt etter hverandre, så
    "jeg " ble til fire mellomrom."""
    hwnd = user32.GetForegroundWindow()
    hkl = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(hwnd, None))
    caps = caps_lock_on()
    held_shifts = [vk for vk in (VK_LSHIFT, VK_RSHIFT) if user32.GetAsyncKeyState(vk) & 0x8000]
    plan: list = []                                  # (vk, scan, flags) eller ("U", tegn)

    def key(vk, up=False, ext=False):
        scan = user32.MapVirtualKeyExW(vk, 0, hkl) & 0xFF
        plan.append((vk, scan, (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if ext else 0)))

    for vk in held_shifts:                           # du holder Shift: slipp den mens vi skriver
        key(vk, up=True, ext=vk == VK_RSHIFT)
    for _ in range(backspaces):
        key(VK_BACK); key(VK_BACK, up=True)
    for ch in text:
        r = user32.VkKeyScanExW(ch, hkl) if len(ch.encode("utf-16-le")) == 2 else -1
        if r == -1 or (r >> 8) & 0x06 or (r & 0xFF) in (0xFF, 0):
            plan.append(("U", ch))                   # finnes ikke direkte på tastaturet (AltGr, emoji ...)
            continue
        vk, shift = r & 0xFF, bool((r >> 8) & 1)
        if caps and ch.isalpha():
            shift = not shift
        if shift:
            key(VK_LSHIFT)
        key(vk); key(vk, up=True)
        if shift:
            key(VK_LSHIFT, up=True)
    for vk in held_shifts:                           # og trykk den ned igjen
        key(vk, ext=vk == VK_RSHIFT)
    return plan


def send_text(backspaces: int, text: str, extra_for) -> bool:
    """Backspace x n + tekst. Vanlige taster sendes i én SendInput (Windows blander ikke andre
    tastetrykk inn i en slik serie). Unicode-tegn sendes ett og ett med en liten pause."""
    plan = _plan_text(backspaces, text)
    n = sum(2 if p[0] == "U" else 1 for p in plan)
    chunks: list[list[INPUT]] = [[]]
    i = 0
    for p in plan:
        if p[0] == "U":
            if chunks[-1]:
                chunks.append([])
            for up in (0, KEYEVENTF_KEYUP):
                chunks[-1].append(_ki(0, ord(p[1]), KEYEVENTF_UNICODE | up, extra_for(i, n))); i += 1
            chunks.append([])
        else:
            vk, scan, flags = p
            chunks[-1].append(_ki(vk, scan, flags, extra_for(i, n))); i += 1
    ok = True
    first = True
    for c in chunks:
        if not c:
            continue
        if not first:
            time.sleep(0.02)
        first = False
        ok = _send(c) and ok
    return ok


def send_keys(events, extra_for) -> bool:
    """Spiller av tastetrykk vi holdt igjen noen millisekunder."""
    n = len(events)
    chunks: list[list[INPUT]] = [[]]
    for i, e in enumerate(events):
        if e.vk == VK_PACKET:
            if e.down and chunks[-1]:
                chunks.append([])                    # unicode: én om gangen (se _plan_text)
            f = KEYEVENTF_UNICODE | (0 if e.down else KEYEVENTF_KEYUP)
            chunks[-1].append(_ki(0, e.scan, f, extra_for(i, n)))
        else:
            f = (KEYEVENTF_EXTENDEDKEY if e.flags & LLKHF_EXTENDED else 0) | (0 if e.down else KEYEVENTF_KEYUP)
            chunks[-1].append(_ki(e.vk, e.scan, f, extra_for(i, n)))
    ok = True
    for k, c in enumerate(c for c in chunks if c):
        if k:
            time.sleep(0.02)
        ok = _send(c) and ok
    return ok


# ---------------------------------------------------------------------------- tastatur
def caps_lock_on() -> bool:
    return bool(user32.GetKeyState(VK_CAPITAL) & 1)


def modifiers_down() -> tuple[bool, bool]:
    shift = bool(user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)
    cmd = any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in CMD_KEYS)
    return shift, cmd


_state = (ctypes.c_ubyte * 256)()
_buf = ctypes.create_unicode_buffer(8)


def translate(vk: int, scan: int, shift: bool, caps: bool) -> str | None:
    """Hvilket tegn gir denne tasten i forgrunnsvinduets tastaturoppsett?"""
    if vk == VK_PACKET:                       # unicode sendt av et annet program (skjermtastatur, emoji)
        ch = chr(scan) if scan else ""
        return ch if len(ch) == 1 and ch.isprintable() else None
    hwnd = user32.GetForegroundWindow()
    hkl = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(hwnd, None))
    _state[VK_SHIFT] = 0x80 if shift else 0
    _state[VK_CAPITAL] = 1 if caps else 0
    n = user32.ToUnicodeEx(vk, scan, _state, _buf, 8, 0x4, hkl)   # 0x4: ikke rør dødtast-tilstanden
    if n == 1:
        ch = _buf.value[:1]
        if ch.isprintable():
            return ch
    return None


# ---------------------------------------------------------------------------- vindu / prosess
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x8
TOKEN_ELEVATION = 20


def _pid_of(hwnd) -> int:
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def process_info(hwnd) -> tuple[str, bool]:
    """(exe-navn, kjører som administrator). Kan vi ikke lese prosessen, regnes den som administrator."""
    pid = _pid_of(hwnd)
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return "", True
    try:
        exe = ""
        buf = ctypes.create_unicode_buffer(520)
        size = wt.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            exe = os.path.basename(buf.value).lower()
        elevated = False
        tok = wt.HANDLE()
        if advapi32.OpenProcessToken(h, TOKEN_QUERY, ctypes.byref(tok)):
            try:
                val, ret = wt.DWORD(), wt.DWORD()
                if advapi32.GetTokenInformation(tok, TOKEN_ELEVATION, ctypes.byref(val), 4, ctypes.byref(ret)):
                    elevated = bool(val.value)
            finally:
                kernel32.CloseHandle(tok)
        else:
            elevated = True
        return exe, elevated
    finally:
        kernel32.CloseHandle(h)


def focus_is_password_field() -> bool:
    """Klassiske Win32-passordfelt (ES_PASSWORD). Nettlesere oppgir ikke dette."""
    try:
        hwnd = user32.GetForegroundWindow()
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        if user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(hwnd, None), ctypes.byref(info)) and info.hwndFocus:
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(info.hwndFocus, cls, 64)
            if "edit" in cls.value.lower():
                return bool(user32.GetWindowLongW(info.hwndFocus, -16) & 0x20)
    except Exception:
        pass
    return False


class WindowWatcher:
    """Husker om forgrunnsvinduet skal ignoreres. Slår bare opp prosessen når vinduet byttes."""

    def __init__(self, blocked_exes, we_are_admin: bool, log=None):
        self.blocked = {e.lower() for e in blocked_exes}
        self.admin = we_are_admin
        self.log = log or (lambda m: None)
        self._hwnd = None
        self._result = (None, False)

    def __call__(self):
        hwnd = user32.GetForegroundWindow()
        if hwnd != self._hwnd:
            self._hwnd = hwnd
            exe, elevated = process_info(hwnd)
            blocked = exe in self.blocked or (elevated and not self.admin)
            self._result = (hwnd, blocked)
        return self._result


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


_mutex = None


def already_running(name: str = "Local\\AutoKorrekturV3", wait: float = 0.0) -> bool:
    """True hvis en annen AutoKorrektur kjører. wait > 0: vent så lenge på at den avslutter (etter oppdatering)."""
    global _mutex
    end = time.monotonic() + wait
    while True:
        h = kernel32.CreateMutexW(None, False, name)
        if ctypes.get_last_error() != 183:          # ERROR_ALREADY_EXISTS
            _mutex = h                              # holdes åpen så lenge vi kjører
            return False
        kernel32.CloseHandle(h)
        if time.monotonic() >= end:
            return True
        time.sleep(0.25)


user32.OpenInputDesktop.restype = wt.HANDLE
user32.OpenInputDesktop.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
user32.CloseDesktop.argtypes = (wt.HANDLE,)
user32.GetUserObjectInformationW.argtypes = (wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD,
                                             ctypes.POINTER(wt.DWORD))


def on_normal_desktop() -> bool:
    """False når PC-en er låst eller et UAC-vindu vises: da går tastetrykk til et eget skrivebord
    som ingen hook kan se, og det er ikke tegn på at hooken er borte."""
    h = user32.OpenInputDesktop(0, False, 0x0001)          # DESKTOP_READOBJECTS
    if not h:
        return False
    try:
        buf = ctypes.create_unicode_buffer(64)
        need = wt.DWORD()
        if not user32.GetUserObjectInformationW(h, 2, buf, ctypes.sizeof(buf), ctypes.byref(need)):  # UOI_NAME
            return True
        return buf.value.lower() == "default"
    finally:
        user32.CloseDesktop(h)


def ms_since_last_input() -> int:
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(lii)):
        return 1 << 30
    return (kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF


# ---------------------------------------------------------------------------- hooken
class HookLoop:
    def __init__(self, router, log=None):
        self.router = router
        self.log = log or (lambda m: None)
        self._kb = self._mouse = None
        self._kb_proc = HOOKPROC(self._keyboard)          # må holdes i live så lenge hooken finnes
        self._mouse_proc = HOOKPROC(self._mouse_fn)
        self._ctrl = CTRLHANDLER(self._on_ctrl)
        self.thread_id = 0
        self.reinstalls = 0         # alle nyinstallasjoner, også forebyggende
        self.lost = 0               # ganger hooken faktisk var borte
        self.lost_info = ""

    KB_QUIET = 30.0

    def _keyboard(self, nCode, wParam, lParam):
        if nCode == 0:
            try:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                from .router import KeyEvent
                ev = KeyEvent(kb.vkCode, kb.scanCode, kb.flags, wParam in (WM_KEYDOWN, WM_SYSKEYDOWN))
                if self.router.on_key(ev, bool(kb.flags & LLKHF_INJECTED), kb.dwExtraInfo or 0):
                    return 1
            except Exception as e:                        # en feil her skal aldri låse tastaturet
                self.log(f"feil i hook: {e!r}")
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    def _mouse_fn(self, nCode, wParam, lParam):
        if nCode == 0:
            try:
                if wParam in WM_MOUSE_DOWN:
                    self.router.on_mouse_click()
                else:
                    self.router.last_event = time.monotonic()
            except Exception:
                pass
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    def _on_ctrl(self, _event):                           # Ctrl+C / lukk konsollvinduet
        user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
        return True

    def _install(self) -> None:
        """Ny hook installeres FØR den gamle fjernes. Begge kalles bare når denne tråden henter
        meldinger, så ingen tastetrykk går tapt eller telles to ganger under byttet."""
        mod = kernel32.GetModuleHandleW(None)
        kb = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc, mod, 0)
        if not kb:
            if self._kb:
                self.log(f"feil: kunne ikke installere tastaturhooken på nytt ({ctypes.get_last_error()})")
                return
            raise OSError(f"Kunne ikke installere tastaturhook (feilkode {ctypes.get_last_error()})")
        mouse = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc, mod, 0)
        self._uninstall()
        self._kb, self._mouse = kb, mouse
        now = time.monotonic()
        self.router.last_event = now
        if hasattr(self.router, "last_key"):
            self.router.last_key = now

    def _uninstall(self) -> None:
        if self._kb:
            user32.UnhookWindowsHookEx(self._kb)
        if self._mouse:
            user32.UnhookWindowsHookEx(self._mouse)
        self._kb = self._mouse = None

    def _watchdog(self, watcher: WindowWatcher) -> None:
        """Windows fjerner en hook uten varsel hvis den har svart for tregt noen ganger, og tastatur-
        og musehooken kan forsvinne hver for seg. To kontroller:
          1. Du bruker PC-en, men ingen av hookene ser noe: installer på nytt med en gang.
          2. Du bruker PC-en, men tastaturhooken har ikke sett en tast på KB_QUIET sekunder (musen kan
             fortsatt virke): installer på nytt i stillhet. Det er ufarlig om du bare brukte musen."""
        last_try = last_quiet = 0.0
        while True:
            time.sleep(1.0)
            try:
                now = time.monotonic()
                idle_ms = ms_since_last_input()
                if idle_ms >= 700:
                    continue
                silent = now - self.router.last_event
                kb_silent = now - getattr(self.router, "last_key", self.router.last_event)
                lost = silent > 2.5 and now - last_try > 10
                quiet = kb_silent > self.KB_QUIET and now - last_quiet > self.KB_QUIET
                if not (lost or quiet):
                    continue
                _, blocked = watcher()
                if blocked and not watcher.admin:
                    continue                              # administratorvindu: hooken får ikke se noe der
                if lost and not on_normal_desktop():
                    continue                              # låst PC / UAC: ingen hook ser tastetrykkene der
                if lost:
                    self.lost_info = (f"stille i {silent:.1f} s, siste input for {idle_ms} ms siden, "
                                      f"forgrunn: {process_info(user32.GetForegroundWindow())[0] or '?'}")
                    last_try = now
                else:
                    last_quiet = now
                user32.PostThreadMessageW(self.thread_id, WM_REINSTALL, 1 if lost else 0, 0)
            except Exception:
                pass

    def quit(self) -> None:
        user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)

    def run(self, watcher: WindowWatcher, on_start=None, on_exit=None) -> None:
        """Installerer hooken og kjører meldingsløkken til quit(). on_start kjøres på denne tråden
        (her lages ikonet ved klokken, som deler meldingsløkken)."""
        self.thread_id = kernel32.GetCurrentThreadId()
        kernel32.SetConsoleCtrlHandler(self._ctrl, True)
        self._install()
        threading.Thread(target=self._watchdog, args=(watcher,), daemon=True, name="watchdog").start()
        if on_start:
            on_start()
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_REINSTALL and not msg.hWnd:
                    self.reinstalls += 1
                    if msg.wParam:
                        self.lost += 1
                        self.log(f"hook: var borte ({self.lost_info}); installerer den på nytt")
                    self._install()
                    if hasattr(self.router, "on_hook_reinstalled"):
                        self.router.on_hook_reinstalled()
                    continue
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self._uninstall()
            if on_exit:
                on_exit()
