"""
AutoKorrektur - prototype. Retter skrivefeil i alle Windows-programmer når du trykker mellomrom.
Start:  python main.py      (høyreklikk start.bat -> Kjør som administrator for å virke i alle vinduer)
Test uten Windows:  python main.py --try "jge liker kaffe"
"""
from __future__ import annotations

import json
import queue
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).parent

DEFAULTS = {
    "nb_wordlist": "data/nb_50k.txt",
    "en_wordlist": "data/en_50k.txt",
    "min_count_nb": 30,
    "min_count_en": 150,
    "correct_on_punctuation": True,
    "aggressiveness": 1.0,
    "toggle_key_vk": 19,                 # 19 = Pause/Break. 145 = Scroll Lock
    "beep_on_toggle": True,
    "start_enabled": True,
    "log_file": None,                    # f.eks. "autokorrektur.log" (obs: logger det du skriver feil)
    "debug": False,                      # True = logger nøyaktig hva som sendes (feilsøking)
    "blocked_processes": [
        "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "conhost.exe",
        "code.exe", "devenv.exe", "pycharm64.exe", "idea64.exe", "notepad++.exe", "sublime_text.exe",
        "acad.exe", "revit.exe", "keepass.exe", "keepassxc.exe", "1password.exe", "bitwarden.exe",
        "mstsc.exe", "vmware.exe", "putty.exe",
    ],
}


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    p = HERE / "config.json"
    if p.exists():
        cfg.update(json.loads(p.read_text(encoding="utf-8")))
    return cfg


def build_engine(cfg):
    from engine import Engine
    eng = Engine(scale=cfg["aggressiveness"])
    eng.load_wordlists(HERE / cfg["nb_wordlist"], HERE / cfg["en_wordlist"], cfg["min_count_nb"], cfg["min_count_en"])
    eng.load_user_files(HERE / "user_words.txt", HERE / "replacements.txt", HERE / "learned_words.txt")
    return eng


def try_text(text: str) -> None:
    cfg = load_config()
    eng = build_engine(cfg)
    out = []
    for w in text.split():
        r = eng.correct(w, allow_capitalized=not out)
        out.append(r.corrected if r else w)
        eng.observe(out[-1])
    print(" ".join(out))


def main() -> None:
    if "--try" in sys.argv:
        try_text(" ".join(sys.argv[sys.argv.index("--try") + 1:]))
        return
    if sys.platform != "win32":
        sys.exit("Overlegget fungerer bare på Windows. Bruk  --try \"tekst\"  for å teste rettemotoren her.")

    import winhook
    from core import Core

    sys.setswitchinterval(0.001)          # hold hook-tråden responsiv
    if winhook.already_running():
        sys.exit("AutoKorrektur kjører allerede.")

    cfg = load_config()
    log_q: "queue.Queue[str]" = queue.Queue()
    log_path = HERE / cfg["log_file"] if cfg.get("log_file") else None

    def logger():                          # skriving skjer i egen tråd så hooken aldri blokkeres
        while True:
            msg = log_q.get()
            line = f"{time.strftime('%H:%M:%S')}  {msg}"
            if sys.stdout:
                try:
                    print(line, flush=True)
                except Exception:
                    pass
            if log_path:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
    threading.Thread(target=logger, daemon=True).start()
    log = log_q.put

    t0 = time.time()
    eng = build_engine(cfg)
    log(f"Ordliste lastet: {len(eng.logp)} ord ({time.time() - t0:.1f} s)")

    def learn(word: str):
        with open(HERE / "learned_words.txt", "a", encoding="utf-8") as f:
            f.write(word.lower() + "\n")
        log(f"lærte at '{word}' er et riktig ord for deg")

    injector = winhook.Injector(log, cfg.get("debug", False))
    injector.start()
    core = Core(eng, injector, cfg["correct_on_punctuation"], log=log, on_learn=learn)
    core.enabled = cfg["start_enabled"]

    # Forvarm kandidatbufferen mens du skriver, så mellomrom-trykket svarer umiddelbart
    cv = threading.Condition()
    latest: list[str | None] = [None]

    def prefetch_worker():
        while True:
            with cv:
                while latest[0] is None:
                    cv.wait()
                w, latest[0] = latest[0], None
            if w not in eng.logp:
                try:
                    eng.suggest(w)
                except Exception:
                    pass

    def submit(word: str):
        with cv:
            latest[0] = word.lower()
            cv.notify()
    threading.Thread(target=prefetch_worker, daemon=True).start()
    core.prefetch = submit

    def toggled(enabled: bool):
        log("PÅ" if enabled else "AV (trykk Pause for å slå på igjen)")
        if cfg["beep_on_toggle"]:
            try:
                import winsound
                threading.Thread(target=winsound.Beep, args=(900 if enabled else 450, 90), daemon=True).start()
            except Exception:
                pass

    app = winhook.KeyboardApp(core, injector, cfg["blocked_processes"], cfg["toggle_key_vk"], toggled, log)
    log(f"Kjører {'som administrator' if winhook.is_admin() else 'UTEN administratorrettigheter (virker ikke i forhøyde vinduer)'}.")
    log("Pause = av/på.  Backspace rett etter en rettelse = angre.  Ctrl+C her = avslutt.")
    app.run()
    log("Avsluttet.")


if __name__ == "__main__":
    main()
