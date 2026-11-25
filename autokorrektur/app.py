"""
app.py - starter AutoKorrektur.

  python -m autokorrektur                 kjør (høyreklikk start.bat -> Kjør som administrator for alle vinduer)
  python -m autokorrektur --try "tekst"   prøv rettemotoren uten å starte hooken
"""
from __future__ import annotations

import json
import queue
import sys
import threading
import time
from pathlib import Path

from .engine import Engine, load_replacements, load_word_file
from .lexicon import START, Lexicon

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

DEFAULTS = {
    "aggressiveness": 1.0,          # 0.7 forsiktig, 1.0 normal, 1.3 retter mer
    "prefer_language": "nb",        # "nb" eller "en": hva motoren antar før den har sett noen ord
    "toggle_key_vk": 19,            # 19 = Pause/Break. 145 = Scroll Lock
    "beep_on_toggle": True,
    "start_enabled": True,
    "show_corrections": True,       # skriv rettelser i konsollvinduet
    "log_file": None,               # f.eks. "autokorrektur.log" (obs: lagrer ordene som ble rettet)
    "blocked_processes": [
        "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "conhost.exe",
        "code.exe", "devenv.exe", "pycharm64.exe", "idea64.exe", "notepad++.exe", "sublime_text.exe",
        "acad.exe", "revit.exe", "teklastructures.exe", "keepass.exe", "keepassxc.exe", "1password.exe",
        "bitwarden.exe", "mstsc.exe", "vmware.exe", "putty.exe",
    ],
    "extra_blocked_processes": [],
}


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    p = ROOT / "config.json"
    if p.exists():
        cfg.update(json.loads(p.read_text(encoding="utf-8-sig")))
    return cfg


def build_engine(cfg) -> Engine:
    lex = Lexicon()
    lex.load(DATA)
    eng = Engine(lex, cfg["aggressiveness"], cfg["prefer_language"])
    user = load_word_file(ROOT / "user_words.txt")
    learned = load_word_file(ROOT / "learned_words.txt")
    eng.ignore |= user | learned
    for w in user | learned:
        lex.add_word(w)                 # også gyldige som rettemål ("prosjketering" -> "prosjektering")
    eng.replacements = load_replacements(ROOT / "replacements.txt")
    return eng


def try_text(text: str) -> None:
    eng = build_engine(load_config())
    out: list[str] = []
    ctx: list = [START]                  # kontekst foran hvert ord i out
    for w in text.split():
        prev = START if not out or out[-1][-1:] in ".!?" else out[-1].lower().strip(".,!?;:")
        r = eng.correct(w, prev, sentence_start=prev == START)
        if out and out[-1].isalpha():
            pair = eng.correct_pair(out[-1], w, ctx[-1], sentence_start=ctx[-1] == START)
            if pair:
                out.pop(); ctx.pop()
                r, prev = pair, ctx[-1] if ctx else START
        fixed = r.corrected if r else w
        for part in fixed.split():
            ctx.append(prev)
            out.append(part)
            eng.observe(part)
            prev = part.lower()
    print(" ".join(out))


def main() -> None:
    if "--try" in sys.argv:
        try_text(" ".join(sys.argv[sys.argv.index("--try") + 1:]))
        return
    if sys.platform != "win32":
        sys.exit("Selve appen virker bare på Windows. Bruk  --try \"tekst\"  for å teste rettemotoren.")

    from . import win32
    from .router import Injector, KeyRouter, Worker
    from .tracker import Tracker

    sys.setswitchinterval(0.001)        # hold hook-tråden rask selv når motoren regner
    if win32.already_running():
        sys.exit("AutoKorrektur kjører allerede.")

    cfg = load_config()
    log_q: "queue.Queue[str]" = queue.Queue()
    log_path = ROOT / cfg["log_file"] if cfg.get("log_file") else None

    def logger():                       # all utskrift i egen tråd, så hooken aldri venter på konsollen
        while True:
            msg = log_q.get()
            line = f"{time.strftime('%H:%M:%S')}  {msg}"
            if sys.stdout:
                try:
                    print(line, flush=True)
                except Exception:
                    pass
            if log_path:
                try:
                    with open(log_path, "a", encoding="utf-8") as f:
                        f.write(line + "\n")
                except OSError:
                    pass
    threading.Thread(target=logger, daemon=True, name="log").start()
    log = log_q.put
    show = log if cfg["show_corrections"] else (lambda m: None)

    t0 = time.perf_counter()
    eng = build_engine(cfg)
    log(f"AutoKorrektur 3 - {len(eng.lex.words)} ord og ordpar lastet på {time.perf_counter() - t0:.1f} s")

    def learn(word: str):
        with open(ROOT / "learned_words.txt", "a", encoding="utf-8") as f:
            f.write(word.lower() + "\n")
        eng.lex.add_word(word.lower())
        log(f"lærte at «{word}» er riktig for deg (lagret i learned_words.txt)")

    admin = win32.is_admin()

    class Output:
        """Det Tracker bruker for å skrive. Sjekker at det er trygt akkurat nå."""
        def allowed(self) -> bool:
            if win32.modifiers_down()[1]:
                return False              # Ctrl/Alt holdes: backspace ville slettet et helt ord
            return not win32.focus_is_password_field()

        def submit(self, make_edit) -> None:
            injector.submit(make_edit)

    worker_ref: list = []
    tracker = Tracker(eng, Output(), submit_job=lambda job: worker_ref[0].submit(job),
                      log=show, on_learn=learn, prefetch=lambda w: worker_ref[0].prefetch(w))
    tracker.enabled = cfg["start_enabled"]
    injector = Injector(tracker.lock, win32.send_text, win32.send_keys, log=log, on_lost=tracker.reset)
    worker = Worker(eng, tracker, log=log)
    worker_ref.append(worker)

    def toggled(on: bool):
        log("PÅ" if on else "AV  (trykk Pause igjen for å slå på)")
        if cfg["beep_on_toggle"]:
            try:
                import winsound
                threading.Thread(target=winsound.Beep, args=(900 if on else 450, 90), daemon=True).start()
            except Exception:
                pass

    watcher = win32.WindowWatcher(cfg["blocked_processes"] + cfg["extra_blocked_processes"], admin, log)
    router = KeyRouter(tracker, injector, win32.translate, watcher, win32.modifiers_down,
                       cfg["toggle_key_vk"], toggled)
    router.caps = win32.caps_lock_on()

    injector.start()
    worker.start()
    hook = win32.HookLoop(router, log)
    log("Kjører " + ("som administrator." if admin else
                     "uten administratorrettigheter (retter ikke i programmer som kjører som administrator)."))
    log("Pause = av/på.  Backspace rett etter en rettelse = angre.  Ctrl+C her = avslutt.")
    hook.run(watcher)
    log(f"Avsluttet. {tracker.corrections} rettelser denne økten.")
    time.sleep(0.2)


if __name__ == "__main__":
    main()
