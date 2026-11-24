# AutoKorrektur 3

Retter skrivefeil automatisk i **alle** Windows-programmer når du trykker mellomrom. Virker på norsk (bokmål) og engelsk, og bruker ordet foran som kontekst.
Du trenger bare Python 3.10 eller nyere. Ingen pip-pakker.

## Kom i gang
1. Dobbeltklikk `start.bat`. Velg heller **Kjør som administrator** hvis den også skal virke i programmer som selv kjører som administrator.
2. Skriv i et hvilket som helst program. Rettelsene vises i konsollvinduet, for eksempel `sp → så`.

| Handling | Effekt |
|---|---|
| **Pause/Break** | slår av og på (med pipelyd) |
| **Backspace rett etter en rettelse** | angrer, og du får tilbake det du skrev. Angrer du samme ord to ganger, lagres det i `learned_words.txt` og rettes aldri igjen |
| **Ctrl+C i konsollvinduet** | avslutter |
| `start_uten_vindu.bat` | kjører uten konsollvindu (avslutt i Oppgavebehandling: `pythonw.exe`) |
| `python -m autokorrektur --try "jge sp deg"` | prøver rettemotoren uten å starte tastaturhooken |

## Filer du kan redigere
- `user_words.txt`: ord som aldri skal rettes (fagord, forkortelser, navn). De kan også være mål for en rettelse.
- `replacements.txt`: faste erstatninger som `mvh2=Med vennlig hilsen`. Kan inneholde tall.
- `config.json`:
  - `aggressiveness`: 0.7 er forsiktig, 1.0 er normal, 1.3 retter mer.
  - `prefer_language`: `nb` eller `en`.
  - `extra_blocked_processes`: programmer som aldri skal røres, for eksempel `["excel.exe"]`.
  - Terminaler, kodeeditorer, CAD-programmer og passordbehandlere er blokkert fra før. Lista står i `autokorrektur/app.py`.

## Hva er nytt i v3
- **Ingen doble mellomrom eller tegn i feil rekkefølge.** v2 holdt tilbake mellomrommet og alt du skrev mens motoren tenkte. Hvis Windows ble utålmodig, slapp det tastetrykket gjennom, og v2 skrev det en gang til. v3 stopper aldri tastetrykkene dine mens motoren tenker. Når rettelsen er klar, sletter v3 tilbake til ordet og skriver rettelsen pluss det du har rukket å skrive etterpå. Hvert tastetrykk er sett, så v3 vet nøyaktig hva som står der. Tastetrykk holdes bare igjen de få millisekundene rettelsen er på vei inn, og spilles av i riktig rekkefølge etterpå.
- **Kontekst.** v3 har en ordpar-modell bygget fra 1,3 millioner nyhetssetninger, og bruker den til å vurdere ordet foran. Den skjønner at `sp` nesten aldri skrives med små bokstaver (`Sp` er Senterpartiet), mens `så` er et av de vanligste ordene. Siden p og å ligger ved siden av hverandre, blir `jeg sp ham` til `jeg så ham`.
- **Respekterer norske sammensatte ord.** `lærerstreik` og `klatretrening` røres ikke, og v3 deler aldri sammensatte ord i to (særskriving). Glemte mellomrom etter småord fikses: `jegliker` blir `jeg liker`.
- **Vakthund.** Windows fjerner en tastaturhook uten varsel hvis den svarer for tregt. v3 merker det og installerer hooken på nytt.
- **Målt kvalitet.** Testet på setninger modellen ikke har sett (`tools/benchmark.py`):

  | | Retter skrivefeil riktig | Feil rettelse | Endrer et riktig ord |
  |---|---|---|---|
  | Norsk | 89 % | 8 % | 0,4 % (mange av disse er ekte skrivefeil i nyhetene) |
  | Engelsk | 92 % | 7 % | 0,3 % |

## Slik virker den
1. `win32.py`: En global tastaturhook (`WH_KEYBOARD_LL`) gjør hvert tastetrykk om til et tegn etter tastaturoppsettet ditt.
2. `tracker.py`: Holder styr på teksten foran markøren. Ved mellomrom finner den ordet og ordet foran. Er den i tvil, lar den ordet være. Det gjelder etter piltast, musklikk og Ctrl-snarveier, og for URL-er, e-post og tall.
3. `engine.py`: Finner kandidater opptil to tastefeil unna og gir hver kandidat poeng etter formelen `7 × tastefeil-kostnad − log P(ord | forrige ord)`. Kostnaden følger det norske tastaturet (`keyboard_model.py`): nabotast og ombytte er billig, helt feil tast er dyrt. Et ord som finnes, endres bare når en kandidat ett tastetrykk unna er minst ca. 700 ganger mer sannsynlig.
4. `router.py`: En egen tråd regner ut rettelsen. Kandidatene beregnes allerede mens du skriver ordet, så svaret er som regel klart før du trykker mellomrom. Rettelsen sendes med én atomisk `SendInput`.

## Testing
- `python -m unittest discover -s tests`: tester motoren og hele kjeden i en simulert Windows-inndatakø. Testene skriver veldig fort mot en treg motor og sjekker at det aldri blir doble mellomrom eller tegn som forsvinner.
- `python tools/benchmark.py --nb <setningsfil>`: måler rettekvaliteten (krever korpuset, se under).

## Data
`data/` er bygget av `tools/build_data.py` fra:
- [Leipzig Corpora Collection](https://wortschatz.uni-leipzig.de): `nob_newscrawl_2019_1M` og `eng_news_2023_300K` (CC BY 4.0).
- [hermitdave/FrequencyWords](https://github.com/hermitdave/FrequencyWords): ord fra filmtekster for hverdagsspråk (CC BY-SA 4.0).

Hver 50. setning i korpusene holdes utenfor modellen og brukes bare til `benchmark.py`.

## Kjente begrensninger
- **Slå av Windows' egen autokorrektur** under Innstillinger → Tid og språk → Skriving. To retteprogrammer samtidig gir rot.
- Første ord etter at du har byttet vindu, klikket eller brukt piltast, rettes ikke. Markøren kan stå midt i et ord.
- Retter ikke ved Enter, fordi meldingen allerede er sendt i chat-apper. Skriv mellomrom før Enter hvis siste ord skal rettes.
- Passordfelt i nettlesere gjenkjennes ikke. Passord uten mellomrom utløser ikke retting, men trykk gjerne Pause før du skriver passord.
- Antivirus eller IT-regler kan reagere på tastaturhooks. Programmet lagrer ingenting av det du skriver (loggfilen er av som standard) og har ingen nettverkskode.
