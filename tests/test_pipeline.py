"""Hele kjeden (hook -> tracker -> motor -> SendInput) i en simulert Windows-inndatakø.
Kjør:  python -m unittest discover -s tests"""
import random
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sim import SimWindows  # noqa: E402


class Pipeline(unittest.TestCase):
    def run_sim(self, typed, delay=0.0, gap=(0.002, 0.012), seed=0, pause_after=None):
        sim = SimWindows(engine_delay=delay)
        if pause_after:
            sim.type(typed[:pause_after], gap=gap, seed=seed)
            sim.settle()
            sim.type(typed[pause_after:], gap=gap, seed=seed + 1)
        else:
            sim.type(typed, gap=gap, seed=seed)
        sim.settle()
        return sim

    def test_sp_becomes_saa(self):
        sim = self.run_sim("jeg sp ham i går ")
        self.assertEqual(sim.field.text, "jeg så ham i går ")

    def test_basic_corrections(self):
        sim = self.run_sim("jge liker kaffe og skal til byem nå ")
        self.assertEqual(sim.field.text, "jeg liker kaffe og skal til byen nå ")

    def test_slow_engine_fast_typing_no_double_spaces(self):
        """Motoren bruker 80 ms per ord mens du skriver med 2-12 ms mellom tastene.
        Rettelsene må komme inn på riktig sted uten ekstra mellomrom."""
        typed = "dette er en lnag setning med mnage feil som skirves veldig fort "
        sim = self.run_sim(typed, delay=0.08)
        self.assertEqual(sim.field.text, "dette er en lang setning med mange feil som skrives veldig fort ")
        self.assertNotIn("  ", sim.field.text)

    def test_tracker_matches_field(self):
        sim = self.run_sim("vi må snakke om prosjketet i mrogen, ok? ", delay=0.03)
        self.assertEqual(sim.field.text, "vi må snakke om prosjektet i morgen, ok? ")
        self.assertTrue(sim.field.text.endswith(sim.tracker.text))

    def test_undo_with_backspace(self):
        sim = self.run_sim("han sa teh ", pause_after=None)
        self.assertEqual(sim.field.text, "han sa the ")
        sim.type("\b")
        sim.settle()
        self.assertEqual(sim.field.text, "han sa teh")
        sim.type(" neste ")
        sim.settle()
        self.assertEqual(sim.field.text, "han sa teh neste ")   # ikke rettet igjen

    def test_english_contractions(self):
        sim = self.run_sim("thats what youre saying, it doesnt work ")
        self.assertEqual(sim.field.text, "that's what you're saying, it doesn't work ")

    def test_punctuation_kept(self):
        sim = self.run_sim("det var bra, men ikek godt nok. ")
        self.assertEqual(sim.field.text, "det var bra, men ikke godt nok. ")

    def test_after_arrow_key_first_word_is_left_alone(self):
        sim = SimWindows()
        sim.type("hei ")
        sim.settle()
        sim.type("←")          # piltast: vi vet ikke lenger hvor markøren står
        sim.type("jge ")
        sim.settle()
        self.assertEqual(sim.field.text, "hei jge ")

    def test_misplaced_space_fixes_both_words(self):
        sim = self.run_sim("I've com eto the cocluision ")
        self.assertEqual(sim.field.text, "I've come to the conclusion ")

    def test_misplaced_space_norwegian_and_undo(self):
        sim = self.run_sim("jeg ha rdet bra ")
        self.assertEqual(sim.field.text, "jeg har det bra ")
        sim = self.run_sim("jeg ha rdet ")
        sim.type("\b")
        sim.settle()
        self.assertEqual(sim.field.text, "jeg ha rdet")

    def test_replacement_with_digit(self):
        sim = SimWindows()
        sim.engine.replacements["mvh2"] = "Med vennlig hilsen"
        sim.type("takk mvh2 ")
        sim.settle()
        self.assertEqual(sim.field.text, "takk Med vennlig hilsen ")

    def test_capitalized_first_word_after_arrow_key_is_corrected(self):
        sim = SimWindows()
        sim.type("hei ")
        sim.settle()
        sim.type("←")          # vi vet ikke hva som står foran, men stor bokstav = nytt ord
        sim.type("Angåendem møtet ")
        sim.settle()
        self.assertEqual(sim.field.text, "hei Angående møtet ")

    def test_first_lowercase_word_after_click_is_corrected_carefully(self):
        sim = SimWindows()
        sim.type("hei ")
        sim.settle()
        sim.type("←")          # som et klikk i et tomt chatfelt: vi vet ikke hva som står foran
        sim.type("prosjketet er ferdig ")
        sim.settle()
        self.assertEqual(sim.field.text, "hei prosjektet er ferdig ")
        for frag in ["ene ", "ingen ", "skapet ", "sjonen "]:   # kan være slutten av et ord: får stå
            sim = SimWindows()
            sim.type("←")
            sim.type(frag)
            sim.settle()
            self.assertEqual(sim.field.text, frag, frag)

    def test_urls_and_emails_untouched(self):
        sim = self.run_sim("se www.vg.no eller skriv til ola@firma.no nå ")
        self.assertEqual(sim.field.text, "se www.vg.no eller skriv til ola@firma.no nå ")

    def test_stress_random_sentences(self):
        """Mange setninger med skrivefeil, svært rask skriving og treg motor.
        Uansett hva som rettes: feltet skal aldri få doble mellomrom eller miste/doble tegn."""
        rng = random.Random(7)
        words = "jeg du vi skal kan ikke det er en på til og med som har var for".split()
        typos = {"jeg": "jge", "ikke": "ikek", "skal": "sakl", "med": "mde", "har": "hra"}
        for round_ in range(6):
            sent = [rng.choice(words) for _ in range(14)]
            typed = " ".join(typos.get(w, w) if rng.random() < 0.4 else w for w in sent) + " "
            sim = self.run_sim(typed, delay=rng.choice([0.0, 0.02, 0.06]), gap=(0.001, 0.006), seed=round_)
            got = sim.field.text
            self.assertNotIn("  ", got, typed)
            self.assertEqual(len(got.split()), len(sent), (typed, got))
            self.assertEqual(sim.injector.stats["timeouts"], 0)


class InjectorSurvivesErrors(unittest.TestCase):
    def test_send_error_does_not_kill_thread(self):
        import threading
        from autokorrektur.router import Injector
        lock = threading.RLock()
        sent, logs = [], []
        calls = {"n": 0}

        def send_text(bs, text, extra_for):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("SendInput krasjet")
            sent.append(text)
            return True

        inj = Injector(lock, send_text, lambda evs, ex: True, log=logs.append)
        inj.TIMEOUT = 0.05
        inj.start()
        with lock:
            inj.submit(lambda: (1, "a"))
            inj.submit(lambda: (1, "b"))
        for _ in range(100):
            if sent:
                break
            time.sleep(0.02)
        self.assertEqual(sent, ["b"])
        self.assertTrue(any(m.startswith("feil ved sending") for m in logs), logs)
        time.sleep(0.3)                                  # ingen hook bekrefter: tidsavbrudd nullstiller
        with lock:
            self.assertFalse(inj.busy())


if __name__ == "__main__":
    unittest.main()
