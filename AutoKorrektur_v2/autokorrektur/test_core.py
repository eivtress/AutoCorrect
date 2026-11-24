"""Simulerer et tekstfelt og skriver gjennom Core, for å teste logikken uten Windows."""
from pathlib import Path
from core import Core
from selftest import make_engine

import threading

class Field:
    def __init__(self):
        self.text = ""
        self.lock = threading.RLock()
        self.jobs = []
    def submit(self, fn):
        self.jobs.append(fn)      # som i Windows: kjøres etter at tastetrykket har nådd feltet
    def flush(self):
        while self.jobs:
            self.jobs.pop(0)()
    def send(self, back, text):
        self.text = self.text[:len(self.text) - back] + text
    def should_skip(self):
        return False

def type_keys(core, field, keys):
    for k in keys:
        if k == "<BS>":
            if not core.on_backspace():
                field.text = field.text[:-1]
        elif k == "<ENTER>":
            core.on_enter(); field.text += "\n"
        elif k == "<NAV>":
            core.on_reset(True)
        elif k == " ":
            if not core.on_space():
                field.text += " "
        else:
            core.on_char(k); field.text += k
        field.flush()

eng = make_engine()
def run(keys, **kw):
    f = Field(); c = Core(eng, f, **kw); c.sentence_start = True
    eng.recent.clear(); eng.ignore.clear(); eng.undo_counts.clear()
    type_keys(c, f, keys if isinstance(keys, list) else list(keys))
    return f.text

def check(name, got, want):
    print(("OK   " if got == want else "FEIL ") + f"{name}: {got!r}" + ("" if got == want else f"  (ventet {want!r})"))

check("enkel rettelse", run("jge liker kaffe "), "jeg liker kaffe ")
check("nabotast", run("jeg skal dra til byem "), "jeg skal dra til byen ")
check("tegnsetting + mellomrom", run("hvordan har du det idga? "), "hvordan har du det idag? ")
check("URL urørt", run("se www.googel.com for mer "), "se www.googel.com for mer ")
check("tall urørt", run("rom 4b2x "), "rom 4b2x ")
check("stor forbokstav midt i setning urørt", run("jeg møtte Eivnd "), "jeg møtte Eivnd ")
check("stor forbokstav ved setningsstart", run("Jge vil hjem. "), "Jeg vil hjem. ")
check("TWo INitial CApitals", run("HAllo "), "Hallo ")
check("angre med backspace", run(list("jge ") + ["<BS>"]), "jge")
check("angre: ordet rettes ikke igjen", run(list("jge ") + ["<BS>"] + list(" ")), "jge ")
check("piltast gjør neste ord urørt", run(list("hei ") + ["<NAV>"] + list("jge ")), "hei jge ")
check("engelsk", run("teh quick brwon fox "), "the quick brown fox ")
check("sammentrekning i engelsk kontekst", run("i think we dont know "), "i think we don't know ")
check("backspace midt i ord", run(list("jgeg") + ["<BS>"] + list(" ")), "jeg ")
check("alt-store urørt", run("IFC modell "), "IFC modell ")
check("apostrof: that's", run("thats nice "), "that's nice ")
check("apostrof: you're / doesn't", run("youre right, it doesnt matter "), "you're right, it doesn't matter ")
check("apostrof med stor forbokstav", run("Thats it. Im done. "), "That's it. I'm done. ")
check("apostrof + skrivefeil", run("it dosent work "), "it doesn't work ")
check("let's bare i engelsk", run("we need to go now lets go "), "we need to go now let's go ")
check("norsk 'hes' urørt", run("jeg er litt hes i dag "), "jeg er litt hes i dag ")
check("angre apostrof", run(list("thats ") + ["<BS>"] + list(" ")), "thats ")
