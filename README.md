# AutoKorrektur 3

Retter skrivefeil automatisk i **alle** Windows-programmer når du trykker mellomrom. Virker på norsk (bokmål) og engelsk, og bruker ordet foran som kontekst.
Du trenger bare Python 3.10 eller nyere. Ingen pip-pakker.

## Kom i gang
**Kolleger:** Pakk ut `AutoKorrektur-<versjon>.zip`, dobbeltklikk `AutoKorrektur.exe` og svar **Ja** for å installere.
Appen trenger ikke Python eller administratorrettigheter. Den starter når du logger på og ligger som et blått ikon ved klokken.

**Utvikling (denne mappen):**
- `python -m autokorrektur --console` starter appen med ikon, og rettelsene vises i konsollen.
- `python -m autokorrektur --try "jge sp deg"` prøver rettemotoren uten å starte tastaturhooken.
- `python tools/package.py --repo bruker/repo` bygger pakken til kolleger. Se [PUBLISERING.md](PUBLISERING.md).

| Handling | Effekt |
|---|---|
| **Pause/Break** | slår av og på (ikonet blir grått) |
| **Backspace rett etter en rettelse** | angrer. Angrer du samme ord to ganger, lærer appen det |
| **Høyreklikk ikonet** | ordlister, siste rettelser, autostart, hvor mye den retter, oppdatering, avslutt |

## Dine filer
Filene ligger i `%APPDATA%\AutoKorrektur`, og oppdateringer rører dem aldri. Åpne dem fra menyen under **Ordlister**. Endringene tas i bruk så snart du lagrer.
- `user_words.txt`: ord som aldri skal rettes (fagord, forkortelser, navn).
- `replacements.txt`: faste erstatninger, for eksempel `mvh2=Med vennlig hilsen`.
- `learned_words.txt`: ord appen har lært fordi du angret rettelsen.
- `config.json`: innstillingene fra menyen, pluss `extra_blocked_processes` for programmer som aldri skal røres.
- `feil.log`: tekniske feilmeldinger, hvis noe går galt. Den inneholder aldri det du skriver.
- `status.json`: appens tilstand, oppdatert hvert minutt: versjon, om den er på, antall rettelser og når tastaturet sist ble sett. Brukes til feilsøking og inneholder aldri det du skriver.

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
4. `router.py`: En egen tråd regner ut rettelsen. Kandidatene beregnes allerede mens du skriver ordet, så svaret er som regel klart før du trykker mellomrom. Rettelsen sendes som vanlige tastetrykk i én atomisk `SendInput`.
5. `tray.py`, `system.py`, `updater.py` og `settings.py` står for ikonet med menyen, autostart og installering, oppdatering via GitHub og filene dine.
6. `launcher/AutoKorrektur.cs` er et lite startprogram. `tools/package.py` kompilerer det med `csc.exe`, som følger med Windows, og pakker det sammen med en innebygd, signert Python fra python.org.

## Testing
- `python -m unittest discover -s tests`: tester motoren og hele kjeden i en simulert Windows-inndatakø. Testene skriver veldig fort mot en treg motor og sjekker at det aldri blir doble mellomrom eller tegn som forsvinner.
- `python tools/benchmark.py`: måler rettekvaliteten på norsk og engelsk og sammenligner med forrige lagrede måling (`--quick` for en rask sjekk, `--save` for å lagre). Korpuset hentes med `python tools/get_data.py`.
- `python tools/live_test.py`: skriver ekte tastetrykk mot appen som kjører, i et eget testvindu.

## Data
`data/` er bygget av `tools/build_data.py` fra:
- [Leipzig Corpora Collection](https://wortschatz.uni-leipzig.de): `nob_newscrawl_2019_1M` og `eng_news_2023_300K` (CC BY 4.0).
- [hermitdave/FrequencyWords](https://github.com/hermitdave/FrequencyWords): ord fra filmtekster for hverdagsspråk (CC BY-SA 4.0).
- [Norsk ordbank bokmål 2005](https://www.nb.no/sprakbanken/ressurskatalog/oai-nb-no-sbr-5/) fra Språkbanken (Universitetet i Bergen og Språkrådet): alle bøyningsformer, så fagord og sjeldne ord ikke «rettes» (CC BY 4.0).
- [SCOWL / en-wl](https://github.com/en-wl/wordlist) hunspell en_US-large og en_GB-large, © Kevin Atkinson m.fl. (MIT-lignende lisens).

Ordbøkene bygges med `python tools/build_dict.py` (se toppen av filen) og lagres som `data/dict_nb.bin` og `data/dict_en.bin`.

Hver 50. setning i korpusene holdes utenfor modellen og brukes bare til `benchmark.py`.

## Kjente begrensninger
- **Slå av Windows' egen autokorrektur** under Innstillinger → Tid og språk → Skriving. To retteprogrammer samtidig gir rot.
- Første ord etter at du har byttet vindu, klikket eller brukt piltast, rettes ikke. Markøren kan stå midt i et ord.
- Retter ikke ved Enter, fordi meldingen allerede er sendt i chat-apper. Skriv mellomrom før Enter hvis siste ord skal rettes.
- Passordfelt i nettlesere gjenkjennes ikke. Passord uten mellomrom utløser ikke retting, men trykk gjerne Pause før du skriver passord.
- Antivirus eller IT-regler kan reagere på tastaturhooks. Programmet lagrer ingenting av det du skriver (loggfilen er av som standard) og har ingen nettverkskode.
