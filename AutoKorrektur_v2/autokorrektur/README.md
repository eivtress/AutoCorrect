# AutoKorrektur (prototype)

Retter skrivefeil automatisk i **alle** Windows-programmer når du trykker mellomrom (eller skriver , . ! ? ; : og så mellomrom).
Norsk (bokmål) og engelsk. Ingen pip-pakker trengs, bare Python 3.10+.

## Kom i gang
1. Installer Python fra python.org (huk av *Add Python to PATH*).
2. Pakk ut mappen, høyreklikk `start.bat` → **Kjør som administrator**
   (uten admin ser den ikke tastetrykk i programmer som selv kjører som admin).
3. Skriv i et hvilket som helst program. Rettelser vises i konsollvinduet: `jge → jeg`.

| Handling | Effekt |
|---|---|
| **Pause/Break** | slår av/på (pip-lyd) |
| **Backspace rett etter en rettelse** | angrer, du får det du skrev. Ordet rettes ikke igjen. Angrer du samme ord to ganger, lagres det i `learned_words.txt` |
| **Ctrl+C i konsollvinduet** | avslutter |
| `start_uten_vindu.bat` | kjører skjult (avslutt via Oppgavebehandling: pythonw.exe) |

## Filer du kan redigere
- `user_words.txt` - ord som aldri skal rettes (fagord, forkortelser, navn).
- `replacements.txt` - faste erstatninger (`pa=på`).
- `config.json` - `aggressiveness` (1.0 normal, 1.3 retter mer, 0.7 forsiktigere), av/på-tast, loggfil.
  Programmer som aldri skal påvirkes (terminal, kodeeditor, CAD, passordbehandlere) står i `blocked_processes` i `main.py`; legg til i `config.json` for å overstyre.

## Hva den bevisst IKKE rører
Ord med STORE bokstaver (IFC, NATO), camelCase, ord med tall, URL-er/e-post (`www.x.no`), ord rett etter piltast/musklikk/Ctrl-snarvei,
ord med stor forbokstav midt i en setning (trolig navn), og klassiske passordfelt. Korte ord (2 bokstaver) rettes bare ved svært sannsynlige feil.

## Slik virker den
1. Global tastaturhook (`WH_KEYBOARD_LL`) bygger opp ordet du skriver, tegn for tegn, riktig for ditt tastaturoppsett.
2. Ved mellomrom slås ordet opp. Står det i ordlisten, gjør den ingenting.
3. Ellers genereres kandidater (opptil to feil) og hver får en poengsum:
   `8 × tastefeil-kostnad − ln(ordfrekvens)`, pluss et lite språkpreg fra de siste ordene (norsk/engelsk).
   Kostnaden er vektet etter tastaturet: nabotast (s→d) er billig, ombytte og dobbeltbokstav er billig, ekstra/manglende bokstav middels, helt feil tast dyrt.
4. Mellomrommet holdes tilbake, og en bakgrunnstråd skriver enten bare mellomrommet eller rettelsen + mellomrom
   (én atomisk `SendInput`). Tastetrykk du gjør i mellomtiden holdes igjen og spilles av etterpå, i samme kø,
   så rekkefølgen alltid blir riktig, uansett hvor fort du skriver.

## Engelske sammentrekninger
`dont doesnt thats youre im ive cant wont theyre whats` m.fl. får apostrof automatisk (`don't`, `that's`, `I'm` ...),
også med skrivefeil (`dosent` → `doesn't`). `lets`, `id` og `hes` endres bare når du skriver engelsk, fordi de også er vanlige ord.
`its`/`it's`, `ill`/`I'll`, `were`/`we're` og `well`/`we'll` røres ikke; der avgjør meningen, ikke stavemåten.

## Testing
- `python selftest.py` - måler rettekvalitet på simulerte tastefeil (ca. 86 % riktig, ca. 13 % feil rettelse; se merknad under).
- `python test_core.py` - tester tilstandsmaskinen mot et simulert tekstfelt.
- `python test_hook_sim.py` - simulerer hooken med treg retting og svært rask skriving.
- `python main.py --try "jge liker kaffe"` - prøver rettemotoren uten å starte hooken.
- Sett `"debug": true` i `config.json` for å se nøyaktig hva som sendes (`⌫×3 + 'jeg '`). Nyttig hvis noe ser rart ut.

## Kjente begrensninger i prototypen
- **Slå av Windows' egen autokorrektur** (Innstillinger → Tid og språk → Skriving: «Autokorriger feilstavede ord» og
  «Vis tekstforslag ved skriving på det fysiske tastaturet»). To retteprogrammer samtidig gir rot.
- Første ord etter at du bytter vindu rettes ikke (sikkerhetsregel, markøren kan stå midt i et ord).
- **Ikke testet på en ekte Windows-maskin ennå.** Motor og logikk er testet; selve Windows-laget (`winhook.py`) er skrevet etter dokumentasjonen og bør prøves forsiktig først, f.eks. i Notisblokk.
- Selftest-tallene er fra *simulerte* feil, ikke dine egne. Den virkelige kvaliteten ser du etter noen dagers bruk.
- Ordliste: hermitdave/FrequencyWords (filmtekster, CC-BY-SA-4.0). Den inneholder en del støy og mangler fagord. Legg dem i `user_words.txt`.
- Ingen setningskontekst ennå: `filne` kan bli `filme` selv om du mente `filen`. Neste steg er bigram-modell (forrige ord som hint).
- Retter ikke ved Enter (i chat-apper er meldingen allerede sendt). Skriv mellomrom før Enter om siste ord skal rettes.
- Virker ikke i programmer som ikke tar imot unicode-tastetrykk (noen spill, enkelte fjernskrivebord). Legg dem i `blocked_processes`.
- Passordfelt i nettlesere gjenkjennes ikke. Passord uten mellomrom/tegnsetting utløser ikke retting, men bruk Pause før du skriver passord for å være sikker.
- Windows kan i sjeldne tilfeller fjerne en hook som bruker for lang tid. Slutter den å virke: restart.
- Antivirus/IT-policy kan reagere på tastaturhooks. Programmet lagrer ingenting av det du skriver (loggfil er av som standard) og har ingen nettverkskode.
