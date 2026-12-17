# Klinkerwachter

Stuurt een Telegram-bericht met link zodra er op Marktplaats een nieuwe advertentie met
(gebakken) klinkers, waaltjes, dikformaten of keiformaten verschijnt **van een particulier**.
Handelaren (verkopers met meer dan 2 advertenties, of op de lijst in `config.json`),
betonklinkers, tegels en "gezocht"-advertenties worden overgeslagen.

Draait gratis bij GitHub, ook als jullie computer uit staat. Er wordt ongeveer elke 3 minuten
gekeken (GitHub start soms een paar minuten later dan gepland).

---

## Eenmalig instellen (± 15 minuten)

### Stap 1 – Telegram-bot maken
1. Open Telegram en zoek **@BotFather** (blauw vinkje).
2. Stuur `/newbot`, kies een naam (bijv. *Klinkerwachter*) en een gebruikersnaam die eindigt op `bot`
   (bijv. *klinkerhof_wachter_bot*).
3. BotFather geeft een **token** (lijkt op `123456789:AAH...`). Bewaar die even, deel hem met niemand.

### Stap 2 – Groep maken zodat jullie allebei de meldingen krijgen
1. Maak in Telegram een nieuwe groep (bijv. *Klinker-inkoop*) met Robin en Margo.
2. Voeg de bot toe aan de groep (zoek op de gebruikersnaam van stap 1).
3. Stuur in de groep een bericht, bijv. `hallo`.
4. Open in een browser: `https://api.telegram.org/bot<TOKEN>/getUpdates`
   (vervang `<TOKEN>` door je token).
5. Zoek in de tekst naar `"chat":{"id":-100...` . Dat getal (inclusief het minteken) is de **chat-ID**.
   *Zie je niets? Stuur nog een bericht in de groep en ververs de pagina.*

### Stap 3 – GitHub-repository maken
1. Maak een gratis account op **github.com** (als je die nog niet hebt).
2. Klik rechtsboven op **+** → **New repository**.
   - Naam: `klinkerwachter`
   - Kies **Public** (dan zijn de minuten onbeperkt gratis; je token blijft geheim, zie stap 4).
   - Klik **Create repository**.
3. Klik op **uploading an existing file** en sleep **alle bestanden uit de uitgepakte zip** erin,
   inclusief de map `.github`. Klik **Commit changes**.
   *Lukt het slepen van de map `.github` niet? Klik dan Add file → Create new file, typ als naam
   `.github/workflows/klinkerwachter.yml` en plak de inhoud van dat bestand.*

### Stap 4 – Token en chat-ID geheim opslaan
1. In de repository: **Settings** → **Secrets and variables** → **Actions** → **New repository secret**.
2. Naam `TELEGRAM_TOKEN`, waarde: de token uit stap 1 → **Add secret**.
3. Nogmaals: naam `TELEGRAM_CHAT_ID`, waarde: de chat-ID uit stap 2 → **Add secret**.

### Stap 5 – Starten
1. Ga naar het tabblad **Actions**. Klik eventueel op *I understand my workflows, go ahead and enable them*.
2. Klik links op **Klinkerwachter** → **Run workflow** → **Run workflow**.
3. Na een paar minuten krijg je in Telegram: *✅ Klinkerwachter is gestart.*
   De eerste keer leert hij alleen welke advertenties en handelaren er al zijn; daarna komen
   alleen nieuwe advertenties door.

Klaar. Vanaf nu draait hij vanzelf.

---

## Aanpassen
Open `config.json` op GitHub en klik op het potloodje:

| Wat | Waar in config.json |
|---|---|
| Zoekwoorden | `zoekwoorden` |
| Een handelaar die toch doorkomt blokkeren | naam toevoegen aan `handelaren_namen` (exact zoals op Marktplaats) |
| Ongewenste soorten overslaan | woord toevoegen aan `sla_over_als_titel_bevat` |
| Strenger/soepeler op handelaren | `max_advertenties_per_verkoper` (standaard 2) |

## Pauzeren of stoppen
Tabblad **Actions** → **Klinkerwachter** → knop **···** → **Disable workflow**.

## Problemen
- **Geen berichten en in Actions staan rode kruisjes** met "mogelijk geblokkeerd": Marktplaats weigert
  dan opvragingen vanaf de servers van GitHub. Laat het weten, dan zetten we hem op jullie eigen pc.
- **Rode kruisjes met "TELEGRAM_TOKEN ontbreekt"**: controleer stap 4 (namen precies zo schrijven).
- GitHub zet geplande taken uit als er 60 dagen niets in de repository verandert. Omdat de wachter
  zelf bijhoudt wat hij gezien heeft, gebeurt dat normaal niet.

Let op: Marktplaats staat geautomatiseerd uitlezen in de voorwaarden officieel niet toe. De wachter
logt niet in (jullie account loopt dus geen risico) en vraagt maar een paar pagina's per paar minuten op.
