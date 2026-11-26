"""
system.py - autostart, snarvei i Start-menyen, installering og avinstallering.
Alt er per bruker (HKCU og %LOCALAPPDATA%), så det trengs aldri administratorrettigheter.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import winreg
from pathlib import Path

from .settings import INSTALL_ROOT, STANDARD_INSTALL, USER_DIR

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "AutoKorrektur"
START_MENU = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
CREATE_NO_WINDOW = 0x08000000


def launcher() -> Path | None:
    """AutoKorrektur.exe for denne kopien (None når vi kjører rett fra Python under utvikling)."""
    if INSTALL_ROOT and (INSTALL_ROOT / "AutoKorrektur.exe").exists():
        return INSTALL_ROOT / "AutoKorrektur.exe"
    return None


def start_command() -> str:
    exe = launcher()
    if exe:
        return f'"{exe}"'
    pyw = Path(sys.executable).with_name("pythonw.exe")
    root = Path(__file__).resolve().parent.parent
    return f'"{pyw}" -c "import sys;sys.path.insert(0,r\'{root}\');import runpy;runpy.run_module(\'autokorrektur\',run_name=\'__main__\')"'


# ------------------------------------------------------------------ autostart
def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, start_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


# ------------------------------------------------------------------ snarvei i Start-menyen
def create_start_menu_shortcut(exe: Path) -> None:
    """Lager AutoKorrektur.lnk via Windows' egen WScript.Shell (stier sendes som miljøvariabler)."""
    env = dict(os.environ, AK_LNK=str(START_MENU / "AutoKorrektur.lnk"), AK_EXE=str(exe), AK_DIR=str(exe.parent))
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:AK_LNK);"
              "$s.TargetPath=$env:AK_EXE;$s.WorkingDirectory=$env:AK_DIR;"
              "$s.Description='Retter skrivefeil mens du skriver';$s.Save()")
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                   env=env, creationflags=CREATE_NO_WINDOW, timeout=30, check=False)


def remove_start_menu_shortcut() -> None:
    try:
        (START_MENU / "AutoKorrektur.lnk").unlink()
    except OSError:
        pass


# ------------------------------------------------------------------ installering
def should_offer_install() -> bool:
    """Kjører vi fra en utpakket zip (Nedlastinger, skrivebordet ...) og ikke fra den faste plassen?"""
    if not INSTALL_ROOT or not launcher():
        return False
    try:
        return INSTALL_ROOT.resolve() != STANDARD_INSTALL.resolve()
    except OSError:
        return True


def install_here_to_standard() -> Path:
    """Kopierer programmet (exe, runtime, aktiv versjon) til %LOCALAPPDATA%\\Programs\\AutoKorrektur."""
    src = INSTALL_ROOT
    dst = STANDARD_INSTALL
    current = (src / "current.txt").read_text(encoding="utf-8").strip()
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / "AutoKorrektur.exe", dst / "AutoKorrektur.exe")
    for name in ("runtime", current):
        if (dst / name).exists():
            shutil.rmtree(dst / name, ignore_errors=True)
        shutil.copytree(src / name, dst / name)
    tmp = dst / "current.txt.tmp"
    tmp.write_text(current, encoding="utf-8")
    os.replace(tmp, dst / "current.txt")
    for extra in ("LES MEG.txt",):
        if (src / extra).exists():
            shutil.copy2(src / extra, dst / extra)
    return dst / "AutoKorrektur.exe"


def start_detached(exe: Path, *args: str) -> None:
    subprocess.Popen([str(exe), *args], cwd=str(exe.parent), close_fds=True,
                     creationflags=0x00000008 | 0x00000200)       # DETACHED_PROCESS | NEW_PROCESS_GROUP


def uninstall(remove_user_files: bool) -> None:
    """Fjerner autostart og snarvei, og sletter programmappen etter at vi har avsluttet."""
    set_autostart(False)
    remove_start_menu_shortcut()
    targets = []
    # Programmappen slettes bare når den er den faste installasjonsmappen (aldri en mappe du valgte selv)
    if INSTALL_ROOT and launcher() and INSTALL_ROOT.resolve() == STANDARD_INSTALL.resolve():
        targets.append(INSTALL_ROOT)
    if remove_user_files:
        targets.append(USER_DIR)
    if targets:
        cmd = "timeout /t 3 /nobreak >nul & " + " & ".join(f'rmdir /s /q "{t}"' for t in targets)
        subprocess.Popen(["cmd.exe", "/c", cmd], creationflags=CREATE_NO_WINDOW, close_fds=True, cwd=os.environ.get("TEMP", "C:\\"))
