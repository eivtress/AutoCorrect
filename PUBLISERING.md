# Slik deler og oppdaterer du AutoKorrektur

## Første gang: lag et GitHub-repo
1. Logg inn på [github.com](https://github.com) (eller lag en gratis konto).
2. Klikk **New repository**, gi det et navn (f.eks. `autokorrektur`) og velg **Public**.
   Repoet må være offentlig, ellers kan ikke kollegenes app laste ned oppdateringene.
3. Noter navnet som `brukernavn/autokorrektur`.

## Hver gang du gir ut en ny versjon
1. Øk versjonsnummeret i `autokorrektur/__init__.py`, for eksempel fra `3.1.0` til `3.1.1`.
2. Bygg pakken. Testene kjøres først, og pakken bygges ikke hvis noen av dem feiler:
   ```
   python tools/package.py --repo brukernavn/autokorrektur --notes "Kort om hva som er nytt"
   ```
   Det lager tre filer i `dist/`:
   - `AutoKorrektur-<versjon>.zip`: hele programmet. Del denne med nye kolleger.
   - `AutoKorrektur-app-<versjon>.zip`: det oppdateringen laster ned.
   - `update.json`: versjonsnummer og sjekksum.
3. Gå til repoet på GitHub og lag en ny release:
   1. Velg **Releases**, så **Draft a new release**.
   2. Lag en tag som heter `v<versjon>`, for eksempel `v3.1.1`.
   3. Dra **alle tre** filene fra `dist/` inn i feltet for vedlegg.
   4. Klikk **Publish release**.
4. Sjekk at utgivelsen er hel: `python tools/verify_release.py <versjon>`.

Kollegenes app ser etter nye versjoner 20 sekunder etter start og deretter hver 12. time.
Når den finner en, viser den et varsel ved klokken. De kan også velge **Se etter oppdateringer nå** i menyen.
Oppdateringen spør alltid før den installerer, og ordlistene deres beholdes.

## Hvordan det henger sammen
- Appen leser `https://github.com/<repo>/releases/latest/download/update.json`.
- Zip-filen installeres bare hvis SHA-256-sjekksummen er nøyaktig den som står i `update.json`.
- Hver versjon får sin egen mappe (`app-3.1.1`), og `current.txt` peker på den aktive versjonen. Feiler en oppdatering, kjører den gamle versjonen videre.
- Bytter du Python-versjon, må kollegene laste ned hele pakken på nytt. Appen sier fra om det selv.

## Installert hos kolleger
| Hva | Hvor |
|---|---|
| Programmet | `%LOCALAPPDATA%\Programs\AutoKorrektur` |
| Ordlister og innstillinger | `%APPDATA%\AutoKorrektur` (røres ikke av oppdateringer) |
| Autostart | `HKCU\...\Run\AutoKorrektur` |
| Snarvei | Start-menyen |

Programmet installeres per bruker, så det trengs ingen administratorrettigheter.
For å avinstallere: høyreklikk ikonet, velg **Innstillinger** og så **Avinstaller**.
