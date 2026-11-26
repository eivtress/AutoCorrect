r"""
settings.py - hvor ting ligger, og innstillingene dine.

  Programmet:   der AutoKorrektur.exe ligger (INSTALL_ROOT), med runtime\ og app-<versjon>\
                (under utvikling: prosjektmappen)
  Dine filer:   %APPDATA%\AutoKorrektur\   config.json, user_words.txt, replacements.txt, learned_words.txt
                De røres aldri av oppdateringer.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent           # mappen som inneholder pakken + data/
DATA = APP_DIR / "data"
DEFAULTS_DIR = Path(__file__).resolve().parent / "defaults"
ASSETS = Path(__file__).resolve().parent / "assets"
INSTALL_ROOT = Path(os.environ["AUTOKORREKTUR_HOME"]) if os.environ.get("AUTOKORREKTUR_HOME") else None
STANDARD_INSTALL = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "AutoKorrektur"
USER_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "AutoKorrektur"

USER_FILES = {
    "words": "user_words.txt",
    "replacements": "replacements.txt",
    "learned": "learned_words.txt",
}

DEFAULTS = {
    "enabled": True,
    "aggressiveness": 1.0,          # 0.7 forsiktig, 1.0 normal, 1.3 retter mer
    "prefer_language": "nb",        # "nb" eller "en": hva motoren antar før den har sett noen ord
    "toggle_key_vk": 19,            # 19 = Pause/Break. 145 = Scroll Lock
    "beep_on_toggle": True,
    "check_updates": True,
    "install_declined": False,      # svarte nei på "installere på denne PC-en?"
    "blocked_processes": [
        "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "conhost.exe",
        "code.exe", "devenv.exe", "pycharm64.exe", "idea64.exe", "notepad++.exe", "sublime_text.exe",
        "acad.exe", "revit.exe", "teklastructures.exe", "keepass.exe", "keepassxc.exe", "1password.exe",
        "bitwarden.exe", "mstsc.exe", "vmware.exe", "putty.exe",
    ],
    "extra_blocked_processes": [],
}
_SAVED_KEYS = ("enabled", "aggressiveness", "prefer_language", "toggle_key_vk", "beep_on_toggle",
               "check_updates", "install_declined", "extra_blocked_processes")


def user_file(kind: str) -> Path:
    return USER_DIR / USER_FILES[kind]


def ensure_user_files() -> None:
    """Første gang: lag %APPDATA%\\AutoKorrektur. Finnes det gamle filer ved siden av programmet
    (fra før denne versjonen), flyttes innholdet med; ellers brukes malene."""
    USER_DIR.mkdir(parents=True, exist_ok=True)
    for name in list(USER_FILES.values()) + ["config.json"]:
        target = USER_DIR / name
        if target.exists():
            continue
        legacy = APP_DIR / name
        template = DEFAULTS_DIR / name
        if legacy.exists():
            shutil.copyfile(legacy, target)
        elif template.exists():
            shutil.copyfile(template, target)


class Config:
    """Innstillingene i %APPDATA%\\AutoKorrektur\\config.json. Lagres når de endres fra menyen."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.data = dict(DEFAULTS)
        p = USER_DIR / "config.json"
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
            if "start_enabled" in raw and "enabled" not in raw:          # gammelt navn
                raw["enabled"] = raw["start_enabled"]
            self.data.update({k: v for k, v in raw.items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass

    def __getitem__(self, key):
        return self.data[key]

    def set(self, key, value) -> None:
        with self._lock:
            self.data[key] = value
            p = USER_DIR / "config.json"
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps({k: self.data[k] for k in _SAVED_KEYS}, indent=2, ensure_ascii=False),
                           encoding="utf-8")
            os.replace(tmp, p)

    def blocked(self) -> list[str]:
        return list(self.data["blocked_processes"]) + list(self.data["extra_blocked_processes"])
