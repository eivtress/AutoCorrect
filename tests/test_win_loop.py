"""Den ekte Windows-meldingsløkken med ikon ved klokken (bare på Windows).
Sender meldinger gjennom løkken og avslutter den, uten å sende tastetrykk.
Kjør:  python -m unittest discover -s tests"""
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@unittest.skipUnless(sys.platform == "win32", "bare Windows")
class MessageLoopTests(unittest.TestCase):
    def test_loop_with_tray_reinstall_run_and_quit(self):
        from autokorrektur import win32
        from autokorrektur.settings import ASSETS
        from autokorrektur.tray import SEP, Item, Tray

        class Router:
            last_event = time.monotonic()

            def on_key(self, ev, injected, extra):
                return False

            def on_mouse_click(self):
                pass

        errors, ran, exited = [], [], []
        hook = win32.HookLoop(Router(), log=lambda m: errors.append(m) if m.startswith("feil") else None)
        holder = {}

        def on_start():
            t = Tray(ASSETS / "icon_on.ico", ASSETS / "icon_off.ico", lambda: [Item("x", lambda: None), SEP],
                     log=errors.append)
            t.CLASS = "AutoKorrekturTrayTest"
            t.create()
            holder["tray"] = t

        def run():
            try:
                hook.run(win32.WindowWatcher([], True), on_start=on_start,
                         on_exit=lambda: (holder["tray"].remove(), exited.append(True)))
            except Exception as e:                      # noqa: BLE001
                errors.append(repr(e))

        th = threading.Thread(target=run, daemon=True)
        th.start()
        for _ in range(50):
            if "tray" in holder:
                break
            time.sleep(0.05)
        self.assertIn("tray", holder, errors)
        win32.user32.PostThreadMessageW(hook.thread_id, win32.WM_REINSTALL, 0, 0)   # vakthunden
        holder["tray"].run_on_ui(lambda: ran.append(True))                         # melding til vinduet
        holder["tray"].set_state(False, "test")
        time.sleep(0.5)
        hook.quit()
        th.join(5)
        self.assertFalse(th.is_alive(), "løkken avsluttet ikke")
        self.assertEqual(errors, [])
        self.assertEqual(hook.reinstalls, 1)
        self.assertEqual(ran, [True])
        self.assertEqual(exited, [True])

    def test_watchdog_reinstalls_quiet_keyboard_hook(self):
        """Musehooken lever (musen beveges), men tastaturhooken har vært stille: installer på nytt."""
        from autokorrektur import win32

        class Router:
            def __init__(self):
                self.last_event = time.monotonic()
                self.last_key = time.monotonic() - 100      # ingen taster sett på lenge
                self.resets = 0

            def on_key(self, ev, injected, extra):
                return False

            def on_mouse_click(self):
                pass

            def on_hook_reinstalled(self):
                self.resets += 1

        router = Router()
        hook = win32.HookLoop(router)
        hook.KB_QUIET = 1.0
        real_idle = win32.ms_since_last_input
        win32.ms_since_last_input = lambda: 0                # "du bruker PC-en"
        stop = threading.Event()

        def mouse_alive():
            while not stop.is_set():
                router.last_event = time.monotonic()
                time.sleep(0.1)

        threading.Thread(target=mouse_alive, daemon=True).start()
        th = threading.Thread(target=lambda: hook.run(win32.WindowWatcher([], True)), daemon=True)
        try:
            th.start()
            for _ in range(60):
                if hook.reinstalls:
                    break
                time.sleep(0.1)
        finally:
            stop.set()
            win32.ms_since_last_input = real_idle
            hook.quit()
            th.join(5)
        self.assertGreaterEqual(hook.reinstalls, 1)
        self.assertGreaterEqual(router.resets, 1)


if __name__ == "__main__":
    unittest.main()
