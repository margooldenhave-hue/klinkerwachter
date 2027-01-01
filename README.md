# Klinkerwachter

Stuurt een Telegram-bericht met link zodra er op Marktplaats of 2dehands.be een nieuwe partij gebruikte gebakken
bestrating verschijnt die interessant is voor de inkoop.

1. **Snelle regels** (`beoordeling.py`) halen duidelijke missers eruit: gereedschap, machines, diensten, beton,
   metselstenen en bekende handelaren. Ze kijken naar wat er wordt aangeboden, niet naar losse woorden.
2. **AI-beoordeling** (Claude) leest daarna de hele advertentie en bekijkt maximaal drie foto's. Bij twijfel, een storing
   of de daglimiet komt de melding toch, met een label.
3. **Knoppen** onder elke melding: Interessant of Niet interessant, met een reden. De laatste reacties gaan als voorbeeld
   mee naar de AI. Een enkele afwijzing sluit nooit een aanbieder of soort steen uit.

Typ in de Telegram-groep `/overzicht` voor alle meldingen en reacties als bestand (Excel), of `/kosten` voor het
verbruik van de AI per maand.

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

### Stap 4b – AI-sleutel (voor de beoordeling van tekst en foto's)
1. Maak op platform.claude.com een sleutel (API key) aan en koop tegoed (minimaal $5).
2. Voeg hem in GitHub op dezelfde manier toe als bij stap 4, met de naam `ANTHROPIC_API_KEY`.
   Zonder deze sleutel werken alleen de snelle regels.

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
| Een woord altijd overslaan (spaarzaam gebruiken) | `altijd_overslaan_als_titel_bevat` |
| Vanaf hoeveel advertenties iemand mogelijk handelaar is | `max_advertenties_per_verkoper` (standaard 2) |
| AI laten meebeslissen over de gewone meldingen | `ai_bij_gewone_meldingen` (standaard `false`: ook met een sleutel verandert er niets) |
| Rem op de AI-kosten | `ai_maximaal_per_dag` (standaard 300) |

## Pauzeren of stoppen
Tabblad **Actions** → **Klinkerwachter** → knop **···** → **Disable workflow**.

## Opslag van reacties
De repository is openbaar. Titels, aanbieders en reacties staan daarom versleuteld in `feedback.enc`. De sleutel komt uit
`TELEGRAM_TOKEN`. Vraag dus eerst `/overzicht` op voordat je bij BotFather een nieuw token maakt, en verwijder daarna
`feedback.enc`. Meldingen zonder reactie worden na 60 dagen gewist, meldingen met reactie na 2 jaar.

## Testen
`python -m pytest tests` test alles zonder internet. **Actions** → **Proef** → **Run workflow** beoordeelt bestaande
advertenties op nummer, zonder iets naar Telegram te sturen.

## Problemen
- **Geen berichten en in Actions staan rode kruisjes** met "mogelijk geblokkeerd": Marktplaats weigert
  dan opvragingen vanaf de servers van GitHub. Laat het weten, dan zetten we hem op jullie eigen pc.
- **Rode kruisjes met "TELEGRAM_TOKEN ontbreekt"**: controleer stap 4 (namen precies zo schrijven).
- GitHub zet geplande taken uit als er 60 dagen niets in de repository verandert. Omdat de wachter
  zelf bijhoudt wat hij gezien heeft, gebeurt dat normaal niet.

Let op: Marktplaats staat geautomatiseerd uitlezen in de voorwaarden officieel niet toe. De wachter
logt niet in (jullie account loopt dus geen risico) en vraagt maar een paar pagina's per paar minuten op.
