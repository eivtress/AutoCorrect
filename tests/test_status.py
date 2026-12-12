"""status.json: appens tilstand for feilsøking. Skal aldri inneholde noe av det du skriver.
Kjør:  python -m unittest discover -s tests"""
import json
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class StatusTests(unittest.TestCase):
    def test_status_has_state_but_no_text(self):
        from autokorrektur.app import App
        app = object.__new__(App)                     # uten hook og ikon
        now = time.monotonic()
        app.started = time.time()
        app.admin = False
        app.tracker = SimpleNamespace(enabled=True, corrections=3, text="hemmelig tekst")
        app.router = SimpleNamespace(last_key=now - 2, last_event=now - 1)
        app.hook = SimpleNamespace(reinstalls=1, lost=0)
        app.injector = SimpleNamespace(stats={"fix": 3, "replayed": 0, "timeouts": 0})
        app.worker = SimpleNamespace(idle=lambda: True)
        s = app.status()
        self.assertEqual(s["rettelser"], 3)
        self.assertEqual(s["hook_installert_på_nytt"], 1)
        self.assertNotIn("hemmelig", json.dumps(s, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
