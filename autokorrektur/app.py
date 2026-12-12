"""
app.py - starter AutoKorrektur med ikon ved klokken.

  AutoKorrektur.exe                       vanlig start (installert eller utpakket)
  python -m autokorrektur                 start fra prosjektmappen (utvikling)
  python -m autokorrektur --console       som over, men skriver rettelsene i konsollen
  python -m autokorrektur --try "tekst"   prøv rettemotoren uten å starte tastaturhooken
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from collections import deque

from . import __version__
from .engine import Engine, load_replacements, load_word_file
from .lexicon import START, Lexicon
from .settings import ASSETS, DATA, USER_DIR, Config, ensure_user_files, user_file

AGGRESSIVENESS = (("Forsiktig", 0.7), ("Normal", 1.0), ("Retter mer", 1.3))


# ============================================================================ motor
def build_engine(cfg) -> Engine:
    lex = Lexicon()
    lex.load(DATA)
    eng = Engine(lex, cfg["aggressiveness"], cfg["prefer_language"])
    reload_user_lists(eng)
    return eng


def reload_user_lists(eng: Engine) -> None:
    """Leser brukerens ordlister på nytt (kalles når filene endres)."""
    user = load_word_file(user_file("words"))
    learned = load_word_file(user_file("learned"))
    undone = eng.session_ignore
    eng.ignore = user | learned | undone
    for w in user | learned:
        eng.lex.add_word(w)              # også gyldige som rettemål ("prosjketering" -> "prosjektering")
    eng.replacements = load_replacements(user_file("replacements"))


def try_text(text: str) -> None:
    ensure_user_files()
    eng = build_engine(Config())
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


# ============================================================================ appen
class App:
    def __init__(self, console: bool):
        from . import system, updater, win32
        from .router import Injector, KeyRouter, Worker
        from .tracker import Tracker
        self.win32, self.system, self.updater = win32, system, updater
        self.console = console
        self.cfg = Config()
        self.recent: deque[str] = deque(maxlen=25)
        self.pending_update: dict | None = None
        self.update_status = ""
        self.quitting = False

        self.eng = build_engine(self.cfg)
        self.admin = win32.is_admin()
        self.started = time.time()
        app = self

        class Output:
            """Det Tracker bruker for å skrive. Sjekker at det er trygt akkurat nå."""
            def allowed(self) -> bool:
                if win32.modifiers_down()[1]:
                    return False          # Ctrl/Alt holdes: backspace ville slettet et helt ord
                return not win32.focus_is_password_field()

            def submit(self, make_edit) -> None:
                app.injector.submit(make_edit)

        self.tracker = Tracker(self.eng, Output(), submit_job=lambda job: self.worker.submit(job),
                               log=self._correction, on_learn=self._learn,
                               prefetch=lambda w: self.worker.prefetch(w))
        self.tracker.enabled = self.cfg["enabled"]
        self.injector = Injector(self.tracker.lock, win32.send_text, win32.send_keys, log=self.log,
                                 on_lost=self.tracker.reset)
        self.worker = Worker(self.eng, self.tracker, log=self.log)
        self.watcher = win32.WindowWatcher(self.cfg.blocked(), self.admin, self.log)
        self.router = KeyRouter(self.tracker, self.injector, win32.translate, self.watcher,
                                win32.modifiers_down, self.cfg["toggle_key_vk"], self._toggled)
        self.router.caps = win32.caps_lock_on()
        self.hook = win32.HookLoop(self.router, self.log)
        self.tray = None

    # ------------------------------------------------------------ logg (ingenting av det du skriver lagres på disk)
    def log(self, msg: str) -> None:
        if self.console:
            try:
                print(f"{time.strftime('%H:%M:%S')}  {msg}", flush=True)
            except Exception:
                pass
        if msg.startswith(("feil", "hook")):          # aldri det du skriver, bare feil og hendelser
            try:
                with open(USER_DIR / "feil.log", "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n")
            except OSError:
                pass

    def _correction(self, msg: str) -> None:
        self.recent.append(f"{time.strftime('%H:%M')}   {msg}")
        if self.console:
            self.log(msg)

    def _learn(self, word: str) -> None:
        w = word.lower()
        with open(user_file("learned"), "a", encoding="utf-8") as f:
            f.write(w + "\n")
        self.eng.lex.add_word(w)
        self.log(f"lærte «{word}»")

    # ------------------------------------------------------------ av/på
    def _tip(self) -> str:
        if not self.tracker.enabled:
            return "AutoKorrektur er AV  (Pause eller klikk for å slå på)"
        return f"AutoKorrektur er på  ·  {self.tracker.corrections} rettelser i dag"

    def _toggled(self, on: bool) -> None:
        """Pause-tasten (kalles på hook-tråden, må være rask)."""
        if self.cfg["beep_on_toggle"]:
            try:
                import winsound
                threading.Thread(target=winsound.Beep, args=(900 if on else 450, 90), daemon=True).start()
            except Exception:
                pass
        threading.Thread(target=self.cfg.set, args=("enabled", on), daemon=True).start()
        if self.tray:
            self.tray.set_state(on, self._tip())

    def set_enabled(self, on: bool) -> None:
        with self.tracker.lock:
            self.tracker.enabled = on
            self.tracker.reset()
        self.cfg.set("enabled", on)
        if self.tray:
            self.tray.set_state(on, self._tip())

    # ------------------------------------------------------------ menyen
    def build_menu(self):
        from .tray import SEP, Item
        on = self.tracker.enabled
        items = [Item(f"AutoKorrektur {__version__}", None)]
        if self.pending_update:
            items.append(Item(f"⬇  Oppdater til versjon {self.pending_update['version']}", self.do_update))
        items += [
            SEP,
            Item("Retting på  (Pause-tasten)", lambda: self.set_enabled(not on), checked=on),
            Item("Siste rettelser ...", self.show_recent),
            SEP,
            Item("Ordlister", sub=[
                Item("Mine ord (rettes aldri) ...", lambda: self.open_file("words")),
                Item("Faste erstatninger ...", lambda: self.open_file("replacements")),
                Item("Lærte ord ...", lambda: self.open_file("learned")),
                SEP,
                Item("Åpne mappen", lambda: os.startfile(USER_DIR)),
            ]),
            Item("Innstillinger", sub=[
                Item("Start automatisk med Windows", self.toggle_autostart, checked=self.system.autostart_enabled()),
                Item("Pip ved av/på", lambda: self.cfg.set("beep_on_toggle", not self.cfg["beep_on_toggle"]),
                     checked=self.cfg["beep_on_toggle"]),
                SEP,
                *[Item(f"{name}", (lambda v=val: self.set_aggressiveness(v)), radio=True,
                       checked=abs(self.cfg["aggressiveness"] - val) < 0.05) for name, val in AGGRESSIVENESS],
                SEP,
                Item("Se etter oppdateringer automatisk", self.toggle_check_updates,
                     checked=self.cfg["check_updates"], enabled=self.updater.available()),
                Item("Avinstaller ...", self.do_uninstall, enabled=self.system.launcher() is not None),
            ]),
            Item(self.update_status or "Se etter oppdateringer nå", self.check_updates_now,
                 enabled=self.updater.available()),
            SEP,
            Item("Avslutt", self.quit),
        ]
        if not self.admin:
            items.insert(-2, Item("(Virker ikke i programmer som kjører som administrator)", None))
        return items

    def open_file(self, kind: str) -> None:
        os.startfile(user_file(kind))

    def show_recent(self) -> None:
        from .tray import message_box
        text = "\n".join(self.recent) if self.recent else "Ingen rettelser ennå."
        message_box(text + "\n\nBackspace rett etter en rettelse angrer den.", "Siste rettelser")

    def toggle_autostart(self) -> None:
        self.system.set_autostart(not self.system.autostart_enabled())

    def set_aggressiveness(self, v: float) -> None:
        self.cfg.set("aggressiveness", v)
        self.eng.scale = v

    def toggle_check_updates(self) -> None:
        self.cfg.set("check_updates", not self.cfg["check_updates"])

    # ------------------------------------------------------------ ordlistene: les på nytt når du lagrer dem
    def _watch_user_files(self) -> None:
        paths = [user_file(k) for k in ("words", "replacements", "learned")]

        def stamp():
            out = []
            for p in paths:
                try:
                    out.append(p.stat().st_mtime_ns)
                except OSError:
                    out.append(0)
            return out
        last = stamp()
        while not self.quitting:
            time.sleep(2)
            now = stamp()
            if now != last:
                last = now
                try:
                    reload_user_lists(self.eng)
                    self.log("ordlistene er lest inn på nytt")
                except Exception as e:
                    self.log(f"feil ved lesing av ordlister: {e!r}")

    # ------------------------------------------------------------ oppdateringer
    def _update_loop(self) -> None:
        time.sleep(20)
        while not self.quitting:
            if self.cfg["check_updates"]:
                self._check(quiet=True)
            time.sleep(12 * 3600)

    def _check(self, quiet: bool) -> None:
        from .tray import message_box
        try:
            m = self.updater.check()
        except Exception as e:
            self.update_status = ""
            if not quiet:
                message_box(f"Fikk ikke kontakt med oppdateringsserveren.\n\n{e}", "AutoKorrektur")
            return
        if m:
            self.pending_update = m
            self.update_status = ""
            if self.tray:
                self.tray.balloon(f"AutoKorrektur {m['version']} er klar",
                                  "Klikk her, eller høyreklikk ikonet og velg «Oppdater».")
            if not quiet:
                self.tray.run_on_ui(self.do_update)
        elif not quiet:
            message_box(f"Du har den nyeste versjonen ({__version__}).", "AutoKorrektur")

    def check_updates_now(self) -> None:
        threading.Thread(target=self._check, args=(False,), daemon=True).start()

    def do_update(self) -> None:
        from .tray import ask_yes_no, message_box
        m = self.pending_update
        if not m:
            return
        notes = f"\n\nNytt:\n{m['notes']}" if m.get("notes") else ""
        if not self.updater.runtime_ok(m):
            if ask_yes_no(f"Versjon {m['version']} krever en ny full pakke.{notes}\n\nÅpne nedlastingen nå?"):
                os.startfile(m.get("full_zip") or m["app_zip"])
            return
        if not ask_yes_no(f"Oppdatere AutoKorrektur fra {__version__} til {m['version']}?{notes}\n\n"
                          "Det tar noen sekunder. Ordlistene dine beholdes."):
            return

        def work():
            try:
                self.updater.install(m)
            except Exception as e:
                self.log(f"feil ved oppdatering: {e!r}")
                self.tray.run_on_ui(lambda: message_box(f"Oppdateringen feilet:\n\n{e}\n\nDu kan fortsette som før.",
                                                        "AutoKorrektur"))
                return
            exe = self.system.launcher()
            if exe:
                self.system.start_detached(exe, "--after-update")
            self.tray.run_on_ui(self.quit)
        threading.Thread(target=work, daemon=True).start()

    def do_uninstall(self) -> None:
        from .tray import ask_yes_no, message_box
        if not ask_yes_no("Avinstallere AutoKorrektur fra denne PC-en?"):
            return
        keep = ask_yes_no("Vil du beholde ordlistene dine (mine ord, erstatninger, lærte ord)?\n\n"
                          f"De ligger i {USER_DIR}")
        self.system.uninstall(remove_user_files=not keep)
        message_box("AutoKorrektur er avinstallert.", "AutoKorrektur")
        self.quit()

    # ------------------------------------------------------------ start/stopp
    def _on_ui_start(self) -> None:
        from .tray import Tray
        self.tray = Tray(ASSETS / "icon_on.ico", ASSETS / "icon_off.ico", self.build_menu,
                         on_click=lambda: self.tray.show_menu(), on_balloon_click=self.do_update, log=self.log)
        self.tray.create()
        self.tray.set_state(self.tracker.enabled, self._tip())

    def quit(self) -> None:
        self.quitting = True
        if self.tray:
            self.tray.remove()
        self.hook.quit()

    def run(self) -> None:
        def thread_died(a):                                  # en tråd som dør stille stopper all retting
            import traceback
            self.log("feil i tråd " + (a.thread.name if a.thread else "?") + ": "
                     + "".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)).strip())
        threading.excepthook = thread_died
        self.injector.start()
        self.worker.start()
        threading.Thread(target=self._watch_user_files, daemon=True, name="files").start()
        threading.Thread(target=self._refresh_tip, daemon=True, name="tip").start()
        if self.updater.available():
            threading.Thread(target=self._update_loop, daemon=True, name="update").start()
            threading.Thread(target=self.updater.cleanup_old_versions, daemon=True).start()
        self.log(f"AutoKorrektur {__version__} kjører" + (" som administrator" if self.admin else ""))
        self.hook.run(self.watcher, on_start=self._on_ui_start, on_exit=lambda: self.tray and self.tray.remove())

    def _refresh_tip(self) -> None:
        last = -1
        n = 0
        while not self.quitting:
            time.sleep(5)
            if self.tray and self.tracker.corrections != last:
                last = self.tracker.corrections
                self.tray.set_state(self.tracker.enabled, self._tip())
            n += 1
            if n % 12 == 1:                                  # hvert minutt
                self._write_status()

    def status(self) -> dict:
        """Tilstanden til appen, uten noe av det du skriver. Skrives til status.json for feilsøking."""
        now = time.monotonic()
        return {
            "versjon": __version__,
            "pid": os.getpid(),
            "oppdatert": time.strftime("%Y-%m-%d %H:%M:%S"),
            "startet": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.started)),
            "på": self.tracker.enabled,
            "administrator": self.admin,
            "rettelser": self.tracker.corrections,
            "sekunder_siden_tast": round(now - self.router.last_key),
            "sekunder_siden_tast_eller_mus": round(now - self.router.last_event),
            "hook_var_borte": self.hook.lost,
            "hook_installert_på_nytt": self.hook.reinstalls,     # inkl. forebyggende hvert 30. sekund
            "sendinger": dict(self.injector.stats),
            "motor_ledig": self.worker.idle(),
        }

    def _write_status(self) -> None:
        try:
            tmp = USER_DIR / "status.json.tmp"
            tmp.write_text(json.dumps(self.status(), ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, USER_DIR / "status.json")
        except Exception:                                    # noqa: BLE001 - feilsøking skal aldri stoppe appen
            pass


def _first_run_install() -> bool:
    """Startet fra en utpakket zip? Tilby å installere. Returnerer True hvis denne prosessen skal avslutte."""
    from . import system
    from .tray import ask_yes_no, message_box
    cfg = Config()
    if not system.should_offer_install() or cfg["install_declined"]:
        return False
    if not ask_yes_no("Installere AutoKorrektur på denne PC-en?\n\n"
                      "• Starter automatisk når du logger på\n"
                      "• Ligger som et ikon ved klokken\n"
                      "• Kan oppdateres fra menyen\n\n"
                      "Trenger ikke administratorrettigheter. (Nei = kjør herfra uten å installere.)"):
        cfg.set("install_declined", True)
        return False
    try:
        exe = system.install_here_to_standard()
        system.create_start_menu_shortcut(exe)
        os.environ["AUTOKORREKTUR_HOME"] = str(exe.parent)        # autostart skal peke på den installerte
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, system.RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, system.RUN_NAME, 0, winreg.REG_SZ, f'"{exe}"')
        system.start_detached(exe, "--after-update", "--installed")
    except Exception as e:
        message_box(f"Installeringen feilet:\n\n{e}\n\nAutoKorrektur kjører herfra i stedet.", "AutoKorrektur")
        return False
    return True


def main() -> None:
    if "--try" in sys.argv:
        try_text(" ".join(sys.argv[sys.argv.index("--try") + 1:]))
        return
    if sys.platform != "win32":
        sys.exit("Selve appen virker bare på Windows. Bruk  --try \"tekst\"  for å teste rettemotoren.")
    sys.setswitchinterval(0.001)        # hold hook-tråden rask selv når motoren regner
    try:
        from . import win32
        from .tray import message_box
        ensure_user_files()
        if _first_run_install():
            return
        if win32.already_running(wait=15 if "--after-update" in sys.argv else 0):
            message_box("AutoKorrektur kjører allerede.\n\nIkonet ligger ved klokken nede til høyre "
                        "(kanskje under pilen ^).", "AutoKorrektur")
            return
        app = App(console="--console" in sys.argv)
        if "--installed" in sys.argv:
            threading.Timer(1.5, lambda: app.tray and app.tray.balloon(
                "AutoKorrektur er installert",
                "Den ligger her ved klokken. Høyreklikk ikonet for ordlister og innstillinger.")).start()
        elif "--after-update" in sys.argv:
            threading.Timer(1.5, lambda: app.tray and app.tray.balloon(
                f"AutoKorrektur er oppdatert til {__version__}", "Alt er klart.")).start()
        app.run()
    except Exception:
        err = traceback.format_exc()
        try:
            USER_DIR.mkdir(parents=True, exist_ok=True)
            with open(USER_DIR / "feil.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n{err}\n")
        except OSError:
            pass
        try:
            from .tray import MB_ICONWARNING, message_box
            message_box(f"AutoKorrektur kunne ikke starte:\n\n{err[-1500:]}", "AutoKorrektur", MB_ICONWARNING)
        except Exception:
            print(err, file=sys.stderr)
        _offer_fix_by_update()


def _offer_fix_by_update() -> None:
    """Etter et krasj ved oppstart: finnes det en nyere versjon, kan den rette feilen. Tilby den."""
    try:
        from . import system, updater
        from .tray import ask_yes_no, message_box
        if not updater.available():
            return
        m = updater.check()
        if not m:
            return
        if not updater.runtime_ok(m):
            if ask_yes_no(f"Versjon {m['version']} er ute og retter kanskje feilen. Den krever en ny full pakke.\n\n"
                          "Åpne nedlastingen?"):
                os.startfile(m.get("full_zip") or m["app_zip"])
            return
        if ask_yes_no(f"Versjon {m['version']} er ute og retter kanskje feilen.\n\nOppdatere nå?"):
            updater.install(m)
            exe = system.launcher()
            if exe:
                system.start_detached(exe, "--after-update")
            else:
                message_box("Oppdatert. Start AutoKorrektur på nytt.", "AutoKorrektur")
    except Exception as e:
        try:
            with open(USER_DIR / "feil.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  feil ved oppdatering etter krasj: {e!r}\n")
        except OSError:
            pass


if __name__ == "__main__":
    main()
