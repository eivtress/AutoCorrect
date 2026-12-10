# AutoKorrektur

AutoKorrektur retter skrivefeil automatisk i alle Windows-programmer i det du avslutter et ord, på norsk bokmål og engelsk (ikke nynorsk). Det skal skje i stillhet, uten å forstyrre skrivingen, og bare når feilen er åpenbar for et menneske som leser teksten.

## Language

### Retting

**Rettelse**:
Et avsluttet ord som AutoKorrektur bytter ut med det ordet du mente, i teksten du skriver.
_Avoid_: forslag, autokorrektur (om én enkelt rettelse)

**Avsluttet ord**:
Et ord du har skrevet ferdig ved å trykke mellomrom eller punktum. Enter avslutter ikke et ord, fordi Enter ofte sender teksten før en rettelse rekker frem. Det er bare avsluttede ord som kan få en rettelse.
_Avoid_: ferdig ord

**Skrivefeil**:
Et ord som ble skrevet annerledes enn du mente, fordi fingrene bommet: nabotast, to bokstaver byttet om, en bokstav for mye eller for lite, eller en stavelse skrevet to ganger.
_Avoid_: stavefeil, tastefeil

**Åpenbar feil**:
En skrivefeil der et menneske som leser teksten, straks ser hvilket ord som var ment. Bare åpenbare feil skal rettes; er det tvil, får ordet stå.

**Feil rettelse**:
En rettelse som gjør ordet til noe annet enn du mente, for eksempel når et riktig fagord blir byttet ut med et vanlig ord.
_Avoid_: falsk rettelse

**Kontekst**:
Ordet foran det avsluttede ordet, som brukes til å avgjøre hvilket ord som var ment ("jeg sp ham" blir "jeg så ham").

**Glemt mellomrom**:
To ord skrevet sammen uten mellomrom ("jegliker"), som rettes til to ord.

**Feilplassert mellomrom**:
Mellomrom trykket ett tegn for tidlig eller for sent, slik at to ord på rad blir feil ("com eto" blir "come to").

**Sammensatt ord**:
Et norsk ord bygget av flere ord ("friksjonskraften", "stålbjelke"). Det deles aldri i to, men en skrivefeil inne i det kan rettes.
_Avoid_: særskriving (det er feilen vi aldri skal lage)

**Setningsstart**:
Det første ordet i en setning, etter punktum, spørsmålstegn, utropstegn eller ny linje.

**Egennavn**:
Navn på personer, steder og organisasjoner. Et ord med stor forbokstav midt i en setning regnes som et egennavn og rettes ikke; ved setningsstart rettes det bare hvis det er veldig nær et vanlig ord og ikke åpenbart er et navn.
_Avoid_: navn (alene, når det kan forveksles med filnavn o.l.)

**Usikker ordstart**:
Det første ordet etter et klikk, en piltast eller et vindusbytte, der AutoKorrektur ikke vet hva som står foran markøren. Slike ord rettes bare forsiktig.

### Ord AutoKorrektur kjenner

**Ordlisten**:
Alle ordene AutoKorrektur regner som riktige, med hvor vanlige de er. Består av vanlige ord og ordboka.
_Avoid_: ordbank, vokabular

**Vanlig ord**:
Et ord som er vanlig i nyheter og hverdagsspråk. Skrivefeil rettes helst til vanlige ord.

**Ordboka**:
Alle gyldige bøyningsformer av alle ord i en fullstendig norsk og engelsk ordbok, også sjeldne ord. Et ord i ordboka er riktig, selv om det er sjeldent.

**Fagord**:
Et riktig, men sjeldent ord fra ditt fagfelt ("flens", "klammer", "kupling"). Fagord skal aldri rettes til vanlige ord.

**Ukjent ord**:
Et ord som ikke står i ordlisten, og som derfor kan være en skrivefeil.

### Dine ord

**Egne ord**:
Ord du selv har lagt inn fordi de aldri skal rettes (fagord, forkortelser, navn).
_Avoid_: brukerord, unntaksliste

**Lærte ord**:
Ord AutoKorrektur har lagt til selv fordi du angret rettelsen av dem to ganger i samme økt. De rettes aldri igjen.

**Fast erstatning**:
En forkortelse du skriver som alltid byttes ut med en bestemt tekst ("mvh2" blir "Med vennlig hilsen").
_Avoid_: snarvei, makro

**Angre**:
Å trykke Backspace rett etter en rettelse, slik at ordet du skrev kommer tilbake. Ordet får da stå resten av økten.

**Økt**:
Tiden fra AutoKorrektur starter til den avsluttes eller PC-en startes på nytt.

### Styring

**På/av**:
Om AutoKorrektur retter nå. Slås av og på med Pause-tasten eller fra ikonet ved klokken.

**Rettenivå**:
Hvor mye AutoKorrektur tør å rette: Forsiktig, Normal eller Retter mer.
_Avoid_: aggressivitet

**Skjermet program**:
Et program eller felt AutoKorrektur aldri retter i: passordfelt, programmer som kjører som administrator, og programmer du har valgt bort.
_Avoid_: blokkert program

**Feillogg**:
Filen der tekniske feil skrives ned. Den inneholder aldri noe av det du skriver.

### Deling med kolleger

**Utgivelse**:
En ny versjon av AutoKorrektur som er lagt ut på GitHub, slik at kolleger kan oppdatere.
_Avoid_: release (i tekst for brukere)

**Full pakke**:
Zip-filen en ny kollega pakker ut og installerer fra. Inneholder alt som trengs.

**Oppdatering**:
Den mindre filen en installert AutoKorrektur henter selv for å bytte til en nyere utgivelse. Dine ord rører den aldri.
