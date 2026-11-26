"""
tray.py - ikonet ved klokken (systemstatusfeltet) med høyreklikkmeny. Bare ctypes.

Ikonet og menyen lever på samme tråd som tastaturhooken (den har allerede en meldingsløkke).
Alt som tar tid (nedlasting, lagring) må gjøres i andre tråder.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

WM_USER, WM_APP, WM_COMMAND, WM_NULL, WM_DESTROY, WM_CLOSE = 0x400, 0x8000, 0x111, 0, 2, 0x10
WM_TRAY = WM_APP + 10
WM_RUN = WM_APP + 11                 # kjør en funksjon på ikon-tråden
WM_CONTEXTMENU, WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x7B, 0x202, 0x203, 0x205
NIN_SELECT, NIN_BALLOONUSERCLICK = WM_USER, WM_USER + 5
NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETVERSION = 0, 1, 2, 4
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO, NIF_SHOWTIP = 0x1, 0x2, 0x4, 0x10, 0x80
NIIF_INFO, NIIF_USER, NIIF_LARGE_ICON = 0x1, 0x4, 0x20
MF_STRING, MF_GRAYED, MF_CHECKED, MF_POPUP, MF_SEPARATOR, MF_RADIOCHECK = 0, 1, 8, 0x10, 0x800, 0x200
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_BOTTOMALIGN = 0x2, 0x100, 0x20
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
MB_OK, MB_YESNO, MB_ICONINFORMATION, MB_ICONQUESTION, MB_ICONWARNING = 0, 4, 0x40, 0x20, 0x30
MB_SETFOREGROUND, MB_TOPMOST, IDYES = 0x10000, 0x40000, 6
WS_POPUP = 0x80000000


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
                ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", wt.HICON)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]


user32.DefWindowProcW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassExW.argtypes = (ctypes.POINTER(WNDCLASSEXW),)
user32.RegisterClassExW.restype = wt.ATOM
user32.CreateWindowExW.argtypes = (wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
user32.CreateWindowExW.restype = wt.HWND
user32.DestroyWindow.argtypes = (wt.HWND,)
user32.LoadImageW.argtypes = (wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT)
user32.LoadImageW.restype = wt.HANDLE
user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
user32.RegisterWindowMessageW.argtypes = (wt.LPCWSTR,)
user32.RegisterWindowMessageW.restype = wt.UINT
user32.CreatePopupMenu.restype = wt.HMENU
user32.AppendMenuW.argtypes = (wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR)
user32.DestroyMenu.argtypes = (wt.HMENU,)
user32.TrackPopupMenuEx.argtypes = (wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, wt.HWND, wt.LPVOID)
user32.TrackPopupMenuEx.restype = wt.BOOL
user32.SetForegroundWindow.argtypes = (wt.HWND,)
user32.PostMessageW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.GetCursorPos.argtypes = (ctypes.POINTER(wt.POINT),)
user32.MessageBoxW.argtypes = (wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT)
shell32.Shell_NotifyIconW.argtypes = (wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
shell32.Shell_NotifyIconW.restype = wt.BOOL
kernel32.GetModuleHandleW.argtypes = (wt.LPCWSTR,)
kernel32.GetModuleHandleW.restype = wt.HMODULE


def load_icon(path: Path, size: int = 0):
    s = size or user32.GetSystemMetrics(49)          # SM_CXSMICON
    return user32.LoadImageW(None, str(path), IMAGE_ICON, s, s, LR_LOADFROMFILE)


def message_box(text: str, title: str = "AutoKorrektur", flags: int = MB_OK | MB_ICONINFORMATION, owner=None) -> int:
    return user32.MessageBoxW(owner, text, title, flags | MB_SETFOREGROUND | MB_TOPMOST)


def ask_yes_no(text: str, title: str = "AutoKorrektur", owner=None) -> bool:
    return message_box(text, title, MB_YESNO | MB_ICONQUESTION, owner) == IDYES


class Item:
    """Ett menyvalg. action=None og sub=None gir en grå overskrift. sep=True gir en skillelinje."""
    def __init__(self, label: str = "", action=None, checked: bool = False, radio: bool = False,
                 enabled: bool = True, sub: list | None = None, sep: bool = False, default: bool = False):
        self.label, self.action, self.checked, self.radio = label, action, checked, radio
        self.enabled, self.sub, self.sep, self.default = enabled, sub, sep, default


SEP = Item(sep=True)


class Tray:
    CLASS = "AutoKorrekturTray"

    def __init__(self, icon_on: Path, icon_off: Path, build_menu, on_click=None, on_balloon_click=None, log=None):
        self.build_menu = build_menu            # () -> list[Item], kalles hver gang menyen åpnes
        self.on_click = on_click or (lambda: None)
        self.on_balloon_click = on_balloon_click or (lambda: None)
        self.log = log or (lambda m: None)
        self.icons = {True: load_icon(icon_on), False: load_icon(icon_off)}
        self.big_icon = load_icon(icon_on, 32)
        self.on = True
        self.tip = "AutoKorrektur"
        self.hwnd = None
        self._proc = WNDPROC(self._wndproc)    # må holdes i live
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self._pending: list = []
        self._actions: dict[int, object] = {}

    # ------------------------------------------------------------ oppsett (på hook-tråden)
    def create(self) -> None:
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = self.CLASS
        wc.hIcon = self.big_icon
        wc.hIconSm = self.icons[True]
        user32.RegisterClassExW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, self.CLASS, "AutoKorrektur", WS_POPUP, 0, 0, 0, 0,
                                           None, None, hinst, None)
        self._add()

    def _nid(self, flags: int) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = flags
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self.icons[self.on]
        nid.szTip = self.tip[:127]
        return nid

    def _add(self) -> None:
        nid = self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP)
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        nid.uVersion = 4                              # NOTIFYICON_VERSION_4
        shell32.Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(nid))

    def remove(self) -> None:
        if self.hwnd:
            nid = self._nid(0)
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))

    # ------------------------------------------------------------ kan kalles fra alle tråder
    def set_state(self, on: bool, tip: str) -> None:
        self.on, self.tip = on, tip
        if self.hwnd:
            nid = self._nid(NIF_ICON | NIF_TIP | NIF_SHOWTIP)
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def balloon(self, title: str, text: str) -> None:
        if not self.hwnd:
            return
        nid = self._nid(NIF_INFO)
        nid.szInfoTitle = title[:63]
        nid.szInfo = text[:255]
        nid.dwInfoFlags = NIIF_USER | NIIF_LARGE_ICON
        nid.hBalloonIcon = self.big_icon
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def run_on_ui(self, fn) -> None:
        """Kjør fn på ikon-tråden (f.eks. for å vise en dialog eller avslutte)."""
        self._pending.append(fn)
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_RUN, 0, 0)

    # ------------------------------------------------------------ meny
    def _fill(self, menu, items: list[Item]) -> None:
        for it in items:
            if it.sep:
                user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            elif it.sub is not None:
                sub = user32.CreatePopupMenu()
                self._fill(sub, it.sub)
                user32.AppendMenuW(menu, MF_POPUP | (0 if it.enabled else MF_GRAYED), sub, it.label)
            else:
                cid = 1000 + len(self._actions)
                self._actions[cid] = it.action
                flags = MF_STRING
                if it.checked:
                    flags |= MF_CHECKED | (MF_RADIOCHECK if it.radio else 0)
                if not it.enabled or it.action is None:
                    flags |= MF_GRAYED
                user32.AppendMenuW(menu, flags, cid, it.label)

    def show_menu(self) -> None:
        self._actions = {}
        menu = user32.CreatePopupMenu()
        try:
            self._fill(menu, self.build_menu())
            pt = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(self.hwnd)
            cid = user32.TrackPopupMenuEx(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_BOTTOMALIGN,
                                          pt.x, pt.y, self.hwnd, None)
            user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        finally:
            user32.DestroyMenu(menu)
        action = self._actions.get(cid)
        if action:
            try:
                action()
            except Exception as e:
                self.log(f"feil i menyvalg: {e!r}")

    # ------------------------------------------------------------ meldinger
    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                event = lparam & 0xFFFF
                if event in (WM_CONTEXTMENU, WM_RBUTTONUP):
                    self.show_menu()
                elif event in (NIN_SELECT, WM_LBUTTONUP):
                    self.on_click()
                elif event == NIN_BALLOONUSERCLICK:
                    self.on_balloon_click()
                return 0
            if msg == WM_RUN:
                while self._pending:
                    fn = self._pending.pop(0)
                    try:
                        fn()
                    except Exception as e:
                        self.log(f"feil: {e!r}")
                return 0
            if msg == self._taskbar_created:            # Utforsker startet på nytt: legg ikonet inn igjen
                self._add()
                return 0
        except Exception as e:
            self.log(f"feil i ikon: {e!r}")
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
