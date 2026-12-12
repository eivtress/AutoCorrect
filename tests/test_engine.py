"""Rettemotoren alene. Kjør:  python -m unittest discover -s tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sim import lexicon  # noqa: E402

from autokorrektur.engine import Engine  # noqa: E402
from autokorrektur.keyboard_model import typo_cost  # noqa: E402
from autokorrektur.lexicon import START  # noqa: E402


def fix(eng, sentence):
    eng.reset_language()
    out, prev = [], START
    for i, w in enumerate(sentence.split()):
        r = eng.correct(w, prev, sentence_start=i == 0)
        f = r.corrected if r else w
        out.append(f)
        eng.observe(f.split()[-1])
        prev = f.split()[-1].lower()
    return " ".join(out)


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = Engine(lexicon())

    def check(self, typed, want):
        self.assertEqual(fix(self.eng, typed), want)

    def test_neighbour_key_sp(self):
        self.check("jeg sp ham i går", "jeg så ham i går")
        self.check("det var sp bra", "det var så bra")

    def test_missing_aa(self):
        self.check("vi ses pa jobb", "vi ses på jobb")

    def test_common_typos(self):
        self.check("jge har ikek tid", "jeg har ikke tid")
        self.check("en lnag dag med mnage møter", "en lang dag med mange møter")

    def test_missing_space(self):
        self.check("jegliker deg", "jeg liker deg")

    def test_real_words_left_alone(self):
        for s in ["vi sa det til dem", "han ringte i ring", "det er en fin dag", "jeg så den",
                  "kan du sende meg rapporten", "hei hvordan går det med deg"]:
            self.check(s, s)

    def test_compounds_not_split_or_changed(self):
        for s in ["det er lærerstreik i dag", "hun driver med klatretrening", "en kjempegammel bil"]:
            self.check(s, s)

    def test_names_and_abbreviations(self):
        self.check("Eivind skrev til Oslo", "Eivind skrev til Oslo")
        self.check("vi bruker IFC og BIM", "vi bruker IFC og BIM")

    def test_english(self):
        self.check("thats what youre saying", "that's what you're saying")
        self.check("i think teh problem is here", "i think the problem is here")

    def test_two_errors_in_long_word(self):
        r = self.eng.correct("cocluision", "the")
        self.assertEqual(r.corrected, "conclusion")

    def test_misplaced_space(self):
        e = self.eng
        e.reset_language()
        self.assertEqual(e.correct_pair("com", "eto", "i've").corrected, "come to")
        e.reset_language()
        self.assertEqual(e.correct_pair("de", "tvar", START, True).corrected, "det var")
        self.assertEqual(e.correct_pair("conclusio", "n", "the").corrected, "conclusion")
        for p, w, c in [("kan", "skje", "det"), ("går", "det", "hvordan"), ("in", "to", "go"),
                        ("a", "lot", "is"), ("for", "bi", "gikk"), ("kom", "mer", "han")]:
            self.assertIsNone(e.correct_pair(p, w, c), (p, w))

    def test_capitalized_first_word(self):
        e = self.eng
        e.reset_language()
        for typed, want in [("Angåendem", "Angående"), ("Jge", "Jeg"), ("Akkuart", "Akkurat"), ("Kanksje", "Kanskje")]:
            self.assertEqual(e.correct(typed, START, True).corrected, want)
        for name in ["Tressel", "Eivind", "Aila", "Dacy", "Sp"]:           # navn får stå
            self.assertIsNone(e.correct(name, START, True), name)

    def test_typos_inside_compound_words(self):
        e = self.eng
        e.reset_language()
        self.assertEqual(e.correct("frisjonskjraften", "på").corrected, "friksjonskraften")
        self.assertEqual(e.correct("skirvefeiler", "mange").corrected, "skrivefeiler")
        for w in ["varmepumpeteknikk", "kneoperasjon", "lærerstreiken"]:   # riktige sammensatte ord
            self.assertIsNone(e.correct(w, None), w)

    def test_doubled_syllable(self):
        e = self.eng
        e.reset_language()
        self.assertEqual(e.correct("prosjektetet", "i").corrected, "prosjektet")
        self.assertEqual(e.correct("Prosjektetet", START, True).corrected, "Prosjektet")
        self.assertEqual(e.correct("dokumentetet", "i").corrected, "dokumentet")

    def test_technical_words_left_alone(self):
        e = self.eng
        e.reset_language()
        for w in ["kupling", "flens", "flenser", "klammer", "klammeren", "søyle", "bøyle", "bjelker",
                  "stålbjelke", "armering"]:
            self.assertIsNone(e.correct(w, "en"), w)
        e.reset_language()
        for w in ["flanges", "clamped", "brackets"]:
            self.assertIsNone(e.correct(w, "the"), w)

    def test_compound_with_short_head(self):
        e = self.eng
        e.reset_language()
        for w in ["ukeplan", "ukeplanen", "bilvei", "hustak"]:      # sammensatte ord med kort førsteledd
            self.assertIsNone(e.correct(w, "en"), w)
        self.assertEqual(e.correct("jegliker", None).corrected, "jeg liker")   # småord: glemt mellomrom

    def test_typo_cost_keyboard(self):
        self.assertLess(typo_cost("sp", "så"), 0.5)          # p og å er naboer
        self.assertLess(typo_cost("ikek", "ikke"), 0.5)      # ombytte
        self.assertGreater(typo_cost("sp", "sa"), 0.9)       # p og a ligger langt fra hverandre

    def test_user_words_and_replacements(self):
        eng = Engine(lexicon())
        eng.ignore.add("jge")
        eng.replacements["mvh2"] = "Med vennlig hilsen"
        self.assertEqual(fix(eng, "jge"), "jge")
        self.assertEqual(fix(eng, "takk mvh2"), "takk Med vennlig hilsen")


if __name__ == "__main__":
    unittest.main()
