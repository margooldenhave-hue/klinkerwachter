#!/usr/bin/env python3
"""
Klinkerwachter - meldt nieuwe Marktplaats-advertenties met (gebakken) klinkers
van particulieren via Telegram.

Werking per controle:
  1. Haalt voor elk zoekwoord de nieuwste advertenties op (zonder in te loggen).
  2. Snelle regels halen duidelijke missers eruit (zie beoordeling.py): ander product, handelarenlijst, te klein.
  3. Claude leest van de rest de hele advertentie en bekijkt de foto's. Lukt dat niet, dan melden we toch.
  4. Stuurt voor elke nog niet eerder gemelde advertentie van vandaag/gisteren een Telegram-bericht met knoppen.
  5. Tussen twee controles door worden de knoppen onder de meldingen verwerkt (zie feedback.py).

Omgevingsvariabelen:
  TELEGRAM_TOKEN, TELEGRAM_CHAT_ID  - verplicht om berichten te versturen
  ANTHROPIC_API_KEY - voor de AI-beoordeling; zonder sleutel werken alleen de snelle regels
  LOOP_MINUTEN (standaard 0 = eenmalig), PAUZE_SECONDEN (standaard 120) - hoe lang en hoe vaak kijken
  DROOGTEST=1 - niets versturen, alleen tonen wat er verstuurd zou worden
"""

import html
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

import beoordeling
import feedback

MAP = os.path.dirname(os.path.abspath(__file__))
CONFIG_PAD = os.path.join(MAP, "config.json")
STATUS_PAD = os.path.join(MAP, "status.json")
FEEDBACK_PAD = os.path.join(MAP, "feedback.enc")

ZOEK_URL = "https://www.marktplaats.nl/lrp/api/search"
BASIS_URL = "https://www.marktplaats.nl"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
    "Accept": "application/json",
    "Accept-Language": "nl-NL,nl;q=0.9",
}
PAGINA_GROOTTE = 30          # Marktplaats geeft maximaal 30 per pagina
PAGINAS_NORMAAL = 5          # max. 150 per zoekwoord; stopt eerder zodra we bij zijn
PAGINAS_EERSTE_KEER = 8      # bij de eerste keer meer ophalen om handelaren te leren kennen
VERKOPER_GEHEUGEN_DAGEN = 365
GEZIEN_GEHEUGEN_DAGEN = 30
HERPLAATST_GEHEUGEN_DAGEN = 30  # zelfde aanbieder, titel, prijs en tekst onder een nieuw nummer: niet nog eens melden
RECENT_DAGEN = 7             # oudere advertenties die nu pas opduiken, zijn meestal alleen omhoog geplaatst
MAANDEN = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]
ANKERS = 30                  # zoveel nieuwste advertenties onthouden we per zoekopdracht
ANKERS_NODIG = 10            # zoveel daarvan moeten we terugzien voordat we stoppen met bladeren
AFGEWEZEN_GEHEUGEN_DAGEN = 180  # zo lang laten we de AI niet opnieuw naar dezelfde afgewezen advertentie kijken
GEMELD_GEHEUGEN_DAGEN = 730  # een advertentie die later omhoog wordt geplaatst, melden we niet nog eens


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- opslag

def laad_json(pad, standaard):
    try:
        with open(pad, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return standaard


def bewaar_json(pad, data):
    tmp = pad + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, pad)


def nu_ts():
    return int(time.time())


def ruim_status_op(status):
    grens_gezien = nu_ts() - GEZIEN_GEHEUGEN_DAGEN * 86400
    status["gezien"] = {k: v for k, v in status["gezien"].items() if v >= grens_gezien}
    grens_gemeld = nu_ts() - GEMELD_GEHEUGEN_DAGEN * 86400
    status["gemeld"] = {k: v for k, v in status.get("gemeld", {}).items() if v >= grens_gemeld}
    grens_her = nu_ts() - HERPLAATST_GEHEUGEN_DAGEN * 86400
    status["herplaatst"] = {k: v for k, v in status.get("herplaatst", {}).items() if v >= grens_her}
    grens_af = nu_ts() - AFGEWEZEN_GEHEUGEN_DAGEN * 86400
    status["afgewezen"] = {k: v for k, v in status.get("afgewezen", {}).items() if v >= grens_af}
    grens_verk = nu_ts() - VERKOPER_GEHEUGEN_DAGEN * 86400
    for sid in list(status["verkopers"]):
        adv = {k: v for k, v in status["verkopers"][sid].items() if v >= grens_verk}
        if adv:
            status["verkopers"][sid] = adv
        else:
            del status["verkopers"][sid]


# ---------------------------------------------------------------- Marktplaats

def sites(cfg):
    """Marktplaats en eventueel 2dehands.be (zelfde systeem)."""
    lijst = [{"naam": "Marktplaats", "basis": "https://www.marktplaats.nl", "prefix": "",
              "zoekwoorden": cfg["zoekwoorden"]}]
    be = cfg.get("2dehands") or {}
    if be.get("aan"):
        lijst.append({"naam": "2dehands.be", "basis": "https://www.2dehands.be", "prefix": "be:",
                      "zoekwoorden": be.get("zoekwoorden", [])})
    return lijst


def haal_pagina(zoekwoord, offset, cfg, basis="https://www.marktplaats.nl"):
    params = []
    if zoekwoord:
        params.append(("query", zoekwoord))
    else:  # hele categorie Tegels en Klinkers
        params += [("l1CategoryId", str(cfg.get("categorie_tuin_en_terras_id", 1847))),
                   ("l2CategoryIds[]", str(cfg.get("categorie_tegels_en_klinkers_id", 280)))]
    params += [
        ("limit", str(PAGINA_GROOTTE)),
        ("offset", str(offset)),
        ("searchInTitleAndDescription", "true"),
        ("sortBy", "SORT_INDEX"),
        ("sortOrder", "DECREASING"),
        ("viewOptions", "list-view"),
    ]
    if zoekwoord and not cfg.get("zoek_ook_buiten_tuin_en_terras", True):
        params.append(("l1CategoryId", str(cfg.get("categorie_tuin_en_terras_id", 1847))))
    url = basis + "/lrp/api/search?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def item_nummer(item_id):
    try:
        return int(str(item_id).lstrip("am"))
    except ValueError:
        return 0


def haal_advertenties(cfg, site, paginas, ankers=None):
    """Geeft een dict sleutel -> advertentie, voor alle zoekopdrachten van een site samen.
    Bovenaan staan Dagtoppers en een blok oudere advertenties. In dat blok kan ook een recente, al bekende
    advertentie staan. Eén bekende is dus geen bewijs dat we bij zijn: we bladeren door tot we ANKERS_NODIG
    van de nieuwste advertenties van de vorige keer hebben teruggezien. 'ankers' wordt hier bijgewerkt."""
    ankers = {} if ankers is None else ankers
    alle = {}
    fouten = 0
    for woord in site["zoekopdrachten"]:
        plek = f"{site['naam']}|{woord or 'categorie'}"
        bekend, terug, nummers = set(ankers.get(plek, [])), set(), set()
        for p in range(paginas if woord else max(paginas, 12)):
            try:
                data = haal_pagina(woord, p * PAGINA_GROOTTE, cfg, site["basis"])
            except Exception as e:  # netwerk- of blokkadefout
                log(f"Fout bij ophalen {site['naam']} '{woord or 'categorie'}' pagina {p + 1}: {e}")
                fouten += 1
                break
            lijst = data.get("listings") or []
            for adv in lijst:
                if adv.get("itemId"):
                    adv["_site"] = site["naam"]
                    adv["_basis"] = site["basis"]
                    adv["_prefix"] = site["prefix"]
                    sleutel = site["prefix"] + adv["itemId"]
                    alle[sleutel] = adv
                    nummers.add(item_nummer(adv["itemId"]))
                    if adv.get("priorityProduct", "NONE") == "NONE" and item_nummer(adv["itemId"]) in bekend:
                        terug.add(item_nummer(adv["itemId"]))
            if len(lijst) < PAGINA_GROOTTE or len(terug) >= ANKERS_NODIG:
                break
            time.sleep(random.uniform(0.8, 1.6))  # rustig aan doen
        ankers[plek] = sorted(bekend | nummers, reverse=True)[:ANKERS]
        time.sleep(random.uniform(0.8, 1.6))
    return alle, fouten


# ---------------------------------------------------------------- filters

def tekst(adv):
    return beoordeling.spelling(f"{adv.get('title', '')} {adv.get('description', '')}")


def verkoper(adv):
    s = adv.get("sellerInformation") or {}
    sid = str(s.get("sellerId", ""))
    return (adv.get("_prefix", "") + sid if sid else ""), (s.get("sellerName") or "").strip()


def is_handelaar(adv, cfg, status):
    sid, naam = verkoper(adv)
    naam_l = naam.lower()
    if adv.get("_site") == "2dehands.be":
        be = cfg.get("2dehands") or {}
        info = adv.get("sellerInformation") or {}
        if naam_l in {n.lower() for n in be.get("handelaren_namen", [])}:
            return "op Belgische handelarenlijst"
        import re
        for stuk in be.get("handelaar_als_naam_bevat", []):
            if re.search(r"(^|[^a-z])" + re.escape(stuk.lower()), naam_l):
                return f"naam bevat '{stuk}'"
        if info.get("isVerified"):
            return "geverifieerd bedrijfsaccount"
        totaal = ((adv.get("otherSellerListings") or {}).get("totalSellerListingsResults") or 0)
        if totaal > be.get("max_advertenties_verkoper_totaal", 5):
            return f"{totaal} advertenties in totaal"
    if sid and not adv.get("_prefix") and sid.isdigit() and int(sid) in set(cfg.get("handelaren_verkopersnummers", [])):
        return "op handelarenlijst"
    if naam_l in {n.lower() for n in cfg.get("handelaren_namen", [])}:
        return "op handelarenlijst"
    for stuk in cfg.get("handelaar_als_naam_bevat", []):
        if stuk.lower() in f" {naam_l} ":
            return f"naam bevat '{stuk.strip()}'"
    return None


def is_eigen(adv, cfg):
    return verkoper(adv)[1].lower() in {n.lower() for n in cfg.get("eigen_namen", [])}


def twijfel_over_aanbieder(adv, cfg, status):
    """Aanwijzingen voor een handelaar. Nooit genoeg om af te wijzen: de AI weegt ze mee, zonder AI komt er een label."""
    hints = []
    aantal = len(status["verkopers"].get(verkoper(adv)[0], {}))
    if aantal > cfg.get("max_advertenties_per_verkoper", 2):
        hints.append(f"deze aanbieder plaatste {aantal} advertenties in Tegels en Klinkers in het afgelopen jaar")
    if beoordeling.WINKEL.search(tekst(adv)):
        hints.append("de tekst bevat woorden die winkels vaak gebruiken")
    return hints


M2_PATROON = None


def te_klein(adv, cfg):
    """Overslaan als de partij kleiner is dan 'minimaal_m2'.
    Kijkt naar het kenmerk Totaaloppervlakte en naar m2-getallen in titel/omschrijving."""
    import re
    global M2_PATROON
    be_site = adv.get("_site") == "2dehands.be"
    minimaal = (cfg.get("2dehands") or {}).get("minimaal_m2", 0) if be_site else cfg.get("minimaal_m2", 0)
    if not minimaal:
        return None
    kenmerken = " ".join(str(a.get("value", "")) for a in
                         (adv.get("attributes") or []) + (adv.get("extendedAttributes") or [])).lower()
    if "minder dan 5 m" in kenmerken:
        return "minder dan 5 m² (kenmerk)"
    if M2_PATROON is None:
        M2_PATROON = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:m2|m²|m\^2|vierkante\s*meter|vierkantemeter|m\s*2\b)")
    getallen = []
    for g in M2_PATROON.findall(tekst(adv)):
        try:
            getallen.append(float(g.replace(".", "").replace(",", ".")) if g.count(".") and len(g.split(".")[-1]) == 3 else float(g.replace(",", ".")))
        except ValueError:
            pass
    if not getallen and not be_site:
        titel = (adv.get("title") or "").lower()
        # "7 tot 8 mtr" klinkers is in de praktijk vierkante meter
        meters = [float(g.replace(",", ".")) for g in re.findall(r"(\d+(?:[.,]\d+)?)\s*(?:mtr|meter)\b", titel)]
        if meters and re.search(r"klinkers|waaltjes|formaat|formaten", titel) and "band" not in titel:
            getallen = meters
        # Van straatklinkers gaan er minstens 40 in een m2: minder dan 800 stuks is dus nooit 20 m2
        stuks = [int(a.replace(".", "")) for a in re.findall(
            r"(\d{1,3}(?:\.\d{3})+|\d{2,5})\s*(?:stuks|st\b|klinkers\b|waaltjes\b)", tekst(adv))]
        if not getallen and stuks and sum(stuks) < 40 * minimaal and re.search(r"klinkers|waaltjes", tekst(adv)) \
                and not re.search(r"kassei|kinderkop(?!jes)|tegel|pallet|big\s?bag|m3|kuub", tekst(adv)):
            return f"maar {sum(stuks)} stuks"
    if getallen and max(getallen) < minimaal:
        return f"maar {max(getallen):g} m²"
    return None


def is_recent(adv):
    """Ook een advertentie die we pas na een paar dagen voor het eerst zien, is nog de moeite waard."""
    d = (adv.get("date") or "").strip().lower()
    if d in ("vandaag", "gisteren", "eergisteren", ""):
        return True
    m = re.match(r"(\d{1,2}) ([a-z]{3})[a-z]*\.? '?(\d{2,4})$", d)
    if not m or m[2] not in MAANDEN:
        return False
    jaar = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
    try:
        geplaatst = datetime(jaar, MAANDEN.index(m[2]) + 1, int(m[1]))
    except ValueError:
        return False
    return datetime.now() - geplaatst <= timedelta(days=RECENT_DAGEN)


# ---------------------------------------------------------------- Telegram

def prijs_tekst(adv):
    p = adv.get("priceInfo") or {}
    soort = p.get("priceType")
    cent = p.get("priceCents") or 0
    euro = f"€ {cent / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return {
        "FIXED": euro,
        "MIN_BID": f"Bieden vanaf {euro}" if cent else "Bieden",
        "FAST_BID": "Bieden",
        "FREE": "Gratis",
        "SEE_DESCRIPTION": "Zie omschrijving",
        "RESERVED": "Gereserveerd",
        "EXCHANGE": "Ruilen",
    }.get(soort, euro if cent else "?")


def bericht(adv, oordeel=None, label=""):
    _, naam = verkoper(adv)
    plaats = (adv.get("location") or {}).get("cityName", "")
    attrs = ", ".join(a.get("value", "") for a in (adv.get("attributes") or []) if a.get("value"))
    omschr = (adv.get("description") or "").strip().replace("\n", " ")
    if len(omschr) > 220:
        omschr = omschr[:220].rsplit(" ", 1)[0] + "…"
    link = adv.get("_basis", BASIS_URL) + adv.get("vipUrl", "")
    vlag = "🇧🇪 <b>2dehands.be</b>\n" if adv.get("_site") == "2dehands.be" else ""
    regels = [
        f"{vlag}🧱 <b>{html.escape(adv.get('title', ''))}</b>",
        f"💶 {html.escape(prijs_tekst(adv))}   📍 {html.escape(plaats)}   👤 {html.escape(naam)}",
    ]
    gegevens = oordeel or beoordeling.feiten_uit_tekst(adv)
    feiten = []
    if gegevens["m2"]:
        feiten.append(f"📐 {getal(gegevens['m2'])} m²")
    if oordeel:
        per_m2 = beoordeling.prijs_per_m2(adv, oordeel)
        if per_m2:
            feiten.append(f"€ {per_m2:.2f} per m²".replace(".", ","))
    if gegevens["verwijderen"] != "onbekend":
        feiten.append("⛏ ligt er nog in" if gegevens["verwijderen"] == "ligt er nog in" else "📦 al opgebroken")
    if feiten:
        regels.append("   ".join(feiten))
    if oordeel:
        teken = "❓ <b>Twijfel:</b>" if oordeel["oordeel"] == "twijfel" else "💡"
        regels.append(f"{teken} {html.escape(oordeel['motivatie'][:250])}")
    if label:
        regels.append(f"⚠️ {html.escape(label)}")
    if attrs:
        regels.append(f"🏷 {html.escape(attrs)}")
    if omschr:
        regels.append(html.escape(omschr))
    regels.append(f'<a href="{html.escape(link)}">👉 Open advertentie</a>')
    return "\n".join(regels)


def getal(x):
    return f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def telegram(methode, wachten=30, **velden):
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{methode}",
                                 data=json.dumps(velden).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=wachten) as r:
        antwoord = json.loads(r.read().decode())
    if not antwoord.get("ok"):
        raise RuntimeError(f"Telegram-fout: {antwoord.get('description')}")
    return antwoord["result"]


def stuur_telegram(tekst_html, chat=None, knoppen=None, stil=False):
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat = (chat or os.environ.get("TELEGRAM_CHAT_ID", "")).strip()
    if not token or not chat:
        raise RuntimeError("TELEGRAM_TOKEN of TELEGRAM_CHAT_ID ontbreekt")
    velden = {"chat_id": chat, "text": tekst_html, "parse_mode": "HTML", "disable_web_page_preview": False,
              "disable_notification": stil}
    if knoppen:
        velden["reply_markup"] = knoppen
    telegram("sendMessage", **velden)


def kosten_tekst(status):
    regels = [f"{m}: {v['aantal']} advertenties beoordeeld, ${v['dollar']:.2f}".replace(".", ",")
              for m, v in sorted(status.get("ai_verbruik", {}).items())[-6:]]
    return "💶 <b>Kosten van de AI per maand</b>\n" + ("\n".join(regels) or "Nog niets verbruikt")


def stuur_overzicht(opslag):
    """Stuurt alle meldingen en reacties als CSV-bestand naar de groep."""
    grens = "klinkerwachter-bestand"
    velden = {"chat_id": os.environ["TELEGRAM_CHAT_ID"].strip(), "caption": f"{len(opslag)} meldingen"}
    delen = [f'--{grens}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in velden.items()]
    delen.append(f'--{grens}\r\nContent-Disposition: form-data; name="document"; filename="klinkerwachter.csv"\r\n'
                 f"Content-Type: text/csv\r\n\r\n{feedback.als_csv(opslag)}\r\n--{grens}--\r\n")
    req = urllib.request.Request(f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN'].strip()}/sendDocument",
                                 data="".join(delen).encode("utf-8"),
                                 headers={"Content-Type": f"multipart/form-data; boundary={grens}"})
    urllib.request.urlopen(req, timeout=60).close()


def verwerk_reacties(status, opslag, seconden):
    """Wacht 'seconden' en verwerkt intussen direct de knoppen onder de meldingen.
    Telegram bewaart reacties 24 uur, dus ook wat tussen twee runs wordt ingedrukt komt aan."""
    einde = time.time() + seconden
    eigen_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    while True:
        rest = int(einde - time.time())
        try:
            updates = telegram("getUpdates", wachten=60, offset=status.get("telegram_offset", 0),
                               timeout=max(0, min(rest, 45)), allowed_updates=["callback_query", "message"])
        except Exception as e:
            # Meestal een hapering van een tel: snel opnieuw proberen, anders lijken de knoppen minutenlang dood
            log(f"Reacties ophalen mislukt, nieuwe poging volgt: {type(e).__name__} {getattr(e, 'reason', '')}")
            if time.time() >= einde:
                return
            time.sleep(max(0, min(5, einde - time.time())))
            continue
        for u in updates:
            status["telegram_offset"] = u["update_id"] + 1
            cb, bericht_in = u.get("callback_query"), u.get("message") or {}
            try:
                if cb:
                    m = cb.get("message") or {}
                    if str((m.get("chat") or {}).get("id")) != eigen_chat:
                        continue
                    nieuw, melding = feedback.verwerk_knop(opslag, cb)
                    # Eerst opslaan, dan pas bevestigen
                    feedback.bewaar(FEEDBACK_PAD, os.environ["TELEGRAM_TOKEN"].strip(), opslag)
                    try:
                        telegram("answerCallbackQuery", callback_query_id=cb["id"], text=melding)
                    except Exception:
                        pass  # te laat beantwoord; de reactie zelf is al opgeslagen
                    if nieuw:
                        try:
                            telegram("editMessageReplyMarkup", chat_id=m["chat"]["id"], message_id=m["message_id"],
                                     reply_markup=nieuw)
                        except urllib.error.HTTPError as e:
                            if e.code != 400:   # 400: zelfde knop nog eens ingedrukt, er verandert dan niets
                                raise
                elif str((bericht_in.get("chat") or {}).get("id")) == eigen_chat:
                    opdracht = (bericht_in.get("text") or "").split("@")[0].strip()
                    if opdracht == "/overzicht":
                        stuur_overzicht(opslag)
                    elif opdracht == "/kosten":
                        stuur_telegram(kosten_tekst(status))
            except Exception as e:
                log(f"Reactie verwerken mislukt: {type(e).__name__}")
        if time.time() >= einde:
            return


# ---------------------------------------------------------------- TenderNed

TENDERNED_URL = "https://www.tenderned.nl/papi/tenderned-rs-tns/v2/publicaties"


def haal_tenders(paginas=2, grootte=100):
    alle = []
    for p in range(paginas):
        url = f"{TENDERNED_URL}?page={p}&size={grootte}"
        req = urllib.request.Request(url, headers={**HEADERS, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode("utf-8"))
        inhoud = data.get("content") or []
        alle.extend(inhoud)
        if data.get("last") or not inhoud:
            break
        time.sleep(1.5)
    return alle


def code(t, veld):
    v = t.get(veld)
    return (v.get("code") or "") if isinstance(v, dict) else ""


def is_gunning(t):
    return code(t, "typePublicatie") == "AGO"


def tender_past(t, tcfg):
    opdrachtgever = (t.get("opdrachtgeverNaam") or "").lower()
    tekst_t = f"{t.get('aanbestedingNaam', '')} {t.get('opdrachtBeschrijving', '')}".lower()
    if not any(o.lower() in opdrachtgever for o in tcfg.get("opdrachtgevers", [])):
        return False
    woorden = tcfg.get("woorden", []) + (tcfg.get("extra_woorden_gunning", []) if is_gunning(t) else [])
    if not any(w.lower() in tekst_t for w in woorden):
        return False
    try:
        datum = datetime.strptime(t.get("publicatieDatum", "")[:10], "%Y-%m-%d")
        if datetime.now() - datum > timedelta(days=tcfg.get("max_dagen_oud", 30)):
            return False
    except ValueError:
        pass
    return True


def pdf_tekst(data):
    """Tekst uit een pdf halen met pypdf (wordt zo nodig eenmalig geïnstalleerd)."""
    try:
        import pypdf
    except ImportError:
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "pypdf"],
                       check=True, timeout=180)
        import pypdf
    import io
    lezer = pypdf.PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in lezer.pages)


def winnaars_uit_tekst(tekst):
    """Zoekt de naam van de winnaar(s) in de tekst van een TenderNed-gunningsbericht.
    Nieuw formaat (eForms): bij elke organisatie staat 'Officiële naam:' en bij de
    winnaar de rol 'Winnaar'. Oud formaat: 'contractant' gevolgd door 'Officiële benaming:'."""
    import re
    namen = []

    def voeg_toe(naam):
        naam = re.sub(r"\s+", " ", naam).strip(" ;:,")
        if naam and len(naam) < 150 and naam not in namen:
            namen.append(naam)

    # eForms: deel per organisatie (ORG-0001, ORG-0002 ...) en kijk welke de rol Winnaar heeft
    delen = re.split(r"(?=ORG-\d{4})", tekst)
    for deel in delen:
        if not deel.startswith("ORG-"):
            continue
        rollen = re.search(r"Rollen van deze organisatie(.{0,400})", deel, re.S)
        if rollen and re.search(r"Winnaar", rollen.group(1)):
            m = re.search(r"Offici[eë]le naam:[ \t]*\n?[ \t]*([^\n]+)", deel)
            if m:
                voeg_toe(m.group(1))
    # eForms: deel 'Informatie over winnaars' / 'Winnaar:'
    if not namen:
        for m in re.finditer(r"Winnaar:?\s*\n?(?:.{0,200}?)Offici[eë]le naam:[ \t]*\n?[ \t]*([^\n]+)", tekst, re.S):
            voeg_toe(m.group(1))
    # oud formaat
    if not namen:
        for m in re.finditer(r"contractant.{0,120}?Offici[eë]le benaming:[ \t]*\n?[ \t]*([^\n]+)", tekst, re.S | re.I):
            voeg_toe(m.group(1))
    return namen


def haal_winnaars(t):
    url = f"{TENDERNED_URL}/{t.get('publicatieId')}/pdf"
    req = urllib.request.Request(url, headers={**HEADERS, "Accept": "application/pdf"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    return winnaars_uit_tekst(pdf_tekst(data))


def gunning_bericht(t, winnaars):
    link = (t.get("link") or {}).get("href") or f"https://www.tenderned.nl/aankondigingen/overzicht/{t.get('publicatieId')}"
    if winnaars:
        wie = "\n".join(f"🏆 <b>{html.escape(w)}</b>" for w in winnaars)
    else:
        wie = "🏆 Winnaar niet automatisch gevonden – staat in het gunningsbericht"
    beschr = (t.get("opdrachtBeschrijving") or "").strip().replace("\n", " ")
    if len(beschr) > 250:
        beschr = beschr[:250].rsplit(" ", 1)[0] + "…"
    regels = [
        "🤝 <b>GEGUND – aannemer bekend (via TenderNed)</b>",
        wie,
        f"<b>{html.escape(t.get('aanbestedingNaam', ''))}</b>",
        f"🏛 {html.escape(t.get('opdrachtgeverNaam', ''))} · gepubliceerd {html.escape(t.get('publicatieDatum', ''))}",
    ]
    if beschr:
        regels.append(html.escape(beschr))
    regels.append("💡 Bel deze aannemer: vrijkomende klinkers opkopen/afvoeren.")
    regels.append(f'<a href="{html.escape(link)}">👉 Open op TenderNed</a>')
    return "\n".join(regels)


def tender_bericht(t):
    def oms(veld):
        v = t.get(veld)
        return v.get("omschrijving", "") if isinstance(v, dict) else (v or "")
    sluit = (t.get("sluitingsDatum") or "")[:16].replace("T", " ")
    beschr = (t.get("opdrachtBeschrijving") or "").strip().replace("\n", " ")
    if len(beschr) > 300:
        beschr = beschr[:300].rsplit(" ", 1)[0] + "…"
    link = (t.get("link") or {}).get("href") or f"https://www.tenderned.nl/aankondigingen/overzicht/{t.get('publicatieId')}"
    regels = [
        "📋 <b>Via TenderNed</b>",
        f"<b>{html.escape(t.get('aanbestedingNaam', ''))}</b>",
        f"🏛 {html.escape(t.get('opdrachtgeverNaam', ''))}",
        f"📄 {html.escape(oms('typePublicatie'))} · {html.escape(oms('typeOpdracht'))}",
        f"📅 Gepubliceerd {html.escape(t.get('publicatieDatum', ''))}" + (f" · sluit {html.escape(sluit)}" if sluit else ""),
    ]
    if beschr:
        regels.append(html.escape(beschr))
    regels.append(f'<a href="{html.escape(link)}">👉 Open op TenderNed</a>')
    return "\n".join(regels)


def tenderned_controle(cfg, status, droogtest):
    tcfg = cfg.get("tenderned") or {}
    if not tcfg.get("aan"):
        return
    if not droogtest and not os.environ.get("TELEGRAM_CHAT_ID_TENDERNED", "").strip():
        return  # alleen naar de aparte groep, nooit naar de gewone klinkergroep
    laatst = status.get("tenderned_laatst", 0)
    if nu_ts() - laatst < tcfg.get("elke_minuten", 60) * 60:
        return
    try:
        tenders = haal_tenders()
    except Exception as e:
        log(f"TenderNed ophalen mislukt: {e}")
        return
    status["tenderned_laatst"] = nu_ts()
    gezien = status.setdefault("tenders", {})
    chat = os.environ.get("TELEGRAM_CHAT_ID_TENDERNED", "").strip() or None
    gemeld = 0
    for t in tenders:
        tid = str(t.get("publicatieId", ""))
        if not tid or tid in gezien:
            continue
        gezien[tid] = nu_ts()
        if not tender_past(t, tcfg):
            continue
        log(f"  TENDERNED: {t.get('aanbestedingNaam')} – {t.get('opdrachtgeverNaam')}")
        if is_gunning(t):
            try:
                winnaars = haal_winnaars(t)
            except Exception as e:
                log(f"  Winnaar ophalen mislukt: {e}")
                winnaars = []
            tekst_bericht = gunning_bericht(t, winnaars)
        else:
            tekst_bericht = tender_bericht(t)
        if droogtest:
            print(tekst_bericht, "\n")
            continue
        try:
            stuur_telegram(tekst_bericht, chat)
            gemeld += 1
            time.sleep(1)
        except Exception as e:
            log(f"  Versturen mislukt: {e}")
            del gezien[tid]
    grens = nu_ts() - 120 * 86400
    status["tenders"] = {k: v for k, v in gezien.items() if v >= grens}
    log(f"TenderNed: {len(tenders)} bekeken, {gemeld} gemeld.")


# ---------------------------------------------------------------- officielebekendmakingen.nl

SRU_URL = "https://repository.overheid.nl/sru"
NS = {"sru": "http://docs.oasis-open.org/ns/search-ws/sruResponse",
      "dcterms": "http://purl.org/dc/terms/", "gzd": "http://standaarden.overheid.nl/sru"}


def haal_bekendmakingen(gemeente, sinds):
    import xml.etree.ElementTree as ET
    query = (f'c.product-area==officielepublicaties AND dt.creator="{gemeente}" '
             f'AND dt.modified>={sinds} sortBy dt.modified /sort.descending')
    url = SRU_URL + "?" + urllib.parse.urlencode({"query": query, "maximumRecords": "200"})
    req = urllib.request.Request(url, headers={**HEADERS, "Accept": "application/xml"})
    with urllib.request.urlopen(req, timeout=60) as r:
        root = ET.fromstring(r.read())
    uit = []
    for rec in root.iter("{http://docs.oasis-open.org/ns/search-ws/sruResponse}record"):
        def g(tag):
            el = rec.find(".//" + tag, NS)
            return (el.text or "").strip() if el is not None and el.text else ""
        uit.append({
            "id": g("dcterms:identifier"),
            "titel": g("dcterms:title"),
            "maker": g("dcterms:creator"),
            "type": g("dcterms:type"),
            "datum": g("dcterms:modified") or g("dcterms:available"),
            "url": g("gzd:preferredUrl") or g("gzd:prefferedUrl"),
        })
    return uit


def bekendmaking_bericht(b):
    return "\n".join([
        "🏛 <b>Via officielebekendmakingen.nl</b>",
        f"<b>{html.escape(b['titel'])}</b>",
        f"📍 Gemeente {html.escape(b['maker'])} · {html.escape(b['type'])} · {html.escape(b['datum'])}",
        f'<a href="{html.escape(b["url"])}">👉 Open bekendmaking</a>',
    ])


def bekendmakingen_controle(cfg, status, droogtest):
    bcfg = cfg.get("bekendmakingen") or {}
    if not bcfg.get("aan"):
        return
    if not droogtest and not os.environ.get("TELEGRAM_CHAT_ID_TENDERNED", "").strip():
        return  # alleen naar de aparte groep, nooit naar de gewone klinkergroep
    if nu_ts() - status.get("bekendmakingen_laatst", 0) < bcfg.get("elke_minuten", 60) * 60:
        return
    gezien = status.setdefault("bekendmakingen", {})
    sinds = (datetime.now() - timedelta(days=bcfg.get("terugkijken_dagen", 3))).strftime("%Y-%m-%d")
    woorden = [w.lower() for w in bcfg.get("woorden", [])]
    chat = os.environ.get("TELEGRAM_CHAT_ID_TENDERNED", "").strip() or None
    gemeld = fouten = 0
    for gemeente in bcfg.get("gemeenten", []):
        try:
            lijst = haal_bekendmakingen(gemeente, sinds)
        except Exception as e:
            log(f"Bekendmakingen {gemeente} mislukt: {e}")
            fouten += 1
            continue
        for b in lijst:
            if not b["id"] or b["id"] in gezien:
                continue
            gezien[b["id"]] = nu_ts()
            if not any(w in b["titel"].lower() for w in woorden):
                continue
            log(f"  BEKENDMAKING: {b['titel']}")
            if droogtest:
                print(bekendmaking_bericht(b), "\n")
                continue
            try:
                stuur_telegram(bekendmaking_bericht(b), chat)
                gemeld += 1
                time.sleep(1)
            except Exception as e:
                log(f"  Versturen mislukt: {e}")
                del gezien[b["id"]]
        time.sleep(1)
    if fouten < len(bcfg.get("gemeenten", [])):
        status["bekendmakingen_laatst"] = nu_ts()
    grens = nu_ts() - 30 * 86400
    status["bekendmakingen"] = {k: v for k, v in gezien.items() if v >= grens}
    log(f"Bekendmakingen: {gemeld} gemeld.")


# ---------------------------------------------------------------- hoofdlus

def controle(cfg, status, droogtest, ronde=1, ai=None, opslag=None):
    """Elke ronde: de hele categorie Tegels en Klinkers (nieuwste eerst).
    Elke 'zoekwoorden_elke_n_rondes' rondes ook de zoekwoorden over heel de site,
    voor advertenties die in een andere categorie zijn geplaatst."""
    totaal_fouten = 0
    n = max(1, int(cfg.get("zoekwoorden_elke_n_rondes", 5)))
    for site in sites(cfg):
        site["zoekopdrachten"] = [None] + (site["zoekwoorden"] if (ronde - 1) % n == 0 else [])
        totaal_fouten += controle_site(cfg, site, status, droogtest, ai, opslag)
    return totaal_fouten


_wacht_op_versturen = {}
ONBEKEND = "Materiaal niet vermeld, bekijk de foto"   # deze meldingen komen zonder geluid binnen


def afdruk(adv):
    """Herkent dezelfde advertentie die onder een nieuw nummer opnieuw is geplaatst. Alleen een code, geen tekst."""
    aanbieder = verkoper(adv)[0]
    if not aanbieder:
        return ""
    inhoud = "|".join([aanbieder, prijs_tekst(adv), " ".join(tekst(adv).split())])
    return hashlib.sha256(inhoud.encode("utf-8")).hexdigest()[:16]


def haal_bytes(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={**HEADERS, "Accept": "*/*"}), timeout=30) as r:
        return r.read(8_000_000)


def lees_hele_advertentie(adv):
    """Vult de omschrijving aan vanaf de advertentiepagina. Lukt dat niet, dan gaan we door met het begin."""
    kort = adv.get("description") or ""
    if len(kort) < 150:
        return False
    try:
        pagina = haal_bytes(adv.get("_basis", BASIS_URL) + adv.get("vipUrl", "")).decode("utf-8", "replace")
        adv["description"] = beoordeling.volledige_omschrijving(pagina, kort)
        time.sleep(random.uniform(0.8, 1.6))
    except Exception as e:
        log(f"  Hele advertentie ophalen mislukt: {type(e).__name__}")
    langer = len(adv["description"]) > len(kort) + 10
    if langer:
        log(f"  hele tekst gelezen: {len(kort)} -> {len(adv['description'])} tekens")
    return langer


def beoordeel(adv, cfg, status, ai, opslag):
    """Geeft (melden, reden voor het logboek, oordeel van de AI of None, label voor in de melding)."""
    stap1, reden = beoordeling.lokaal(adv, cfg)
    if stap1 == "weg":
        return False, reden, None, ""
    klein = te_klein(adv, cfg)
    if klein:
        return False, klein, None, ""
    if not is_recent(adv):
        return False, f"niet nieuw ({adv.get('date')})", None, ""
    if is_eigen(adv, cfg):
        return False, "eigen advertentie", None, ""
    hints = twijfel_over_aanbieder(adv, cfg, status)
    handelaar = is_handelaar(adv, cfg, status)
    if handelaar and "lijst" not in handelaar and ai:
        # Een bedrijfsnaam of zakelijk account zegt niet genoeg: het kan een stratenmaker of aannemer zijn
        hints.append(f"mogelijk een bedrijf ({handelaar})")
        handelaar = None
    if handelaar:
        # Bekende handelaren alleen laten beoordelen als de partij dringend weg lijkt te moeten
        if not ai or not beoordeling.dringend(adv):
            return False, handelaar, None, ""
        hints.append("deze aanbieder staat bekend als handelaar")

    label = ""
    if ai:
        vandaag = datetime.now().strftime("%Y-%m-%d")
        teller = status.get("ai_teller") or {}
        teller = teller if teller.get("dag") == vandaag else {"dag": vandaag, "aantal": 0}
        if teller["aantal"] >= cfg.get("ai_maximaal_per_dag", 300):
            label = "Niet door AI bekeken (daglimiet bereikt)"
        else:
            teller["aantal"] += 1
            status["ai_teller"] = teller
            try:
                omschrijving = adv.get("description") or ""
                try:
                    pagina = haal_bytes(adv.get("_basis", BASIS_URL) + adv.get("vipUrl", "")).decode("utf-8", "replace")
                    omschrijving = beoordeling.volledige_omschrijving(pagina, omschrijving)
                    adv["description"] = omschrijving
                    time.sleep(random.uniform(0.8, 1.6))
                except Exception as e:
                    log(f"  Hele advertentie ophalen mislukt: {type(e).__name__}")
                fotos = []
                for url in beoordeling.foto_urls(adv):
                    try:
                        blok = beoordeling.foto_blok(haal_bytes(url))
                        if blok:
                            fotos.append(blok)
                    except Exception:
                        pass  # zonder deze foto verder
                inhoud = beoordeling.advertentie_tekst(adv, prijs_tekst(adv), omschrijving, hints)
                oordeel = beoordeling.met_ai(ai, inhoud, fotos, feedback.voorbeelden(opslag or {}),
                                             status.setdefault("ai_verbruik", {}))
                melden = oordeel["oordeel"] != "niet interessant"
                return melden, f"AI: {oordeel['oordeel']}, {oordeel['reden_afwijzing'] or oordeel['materiaal']}", oordeel, ""
            except Exception as e:
                log(f"  AI-beoordeling mislukt: {type(e).__name__}")
                label = "Niet door AI bekeken (storing)"
    if handelaar:
        return False, handelaar, None, ""
    if not label:
        reden_weg = beoordeling.zonder_ai(adv)
        if not reden_weg and lees_hele_advertentie(adv):
            # De zoekresultaten geven maar het begin van de tekst; materiaal en m2 staan vaak verderop
            reden_weg = te_klein(adv, cfg) or beoordeling.zonder_ai(adv)
        if reden_weg:
            return False, reden_weg, None, ""
    veel = len(status["verkopers"].get(verkoper(adv)[0], {})) >= 10
    if not label and (veel or beoordeling.WINKEL.search(tekst(adv))):
        label = "Mogelijk een handelaar"
    elif not label and not beoordeling.materiaal_bekend(adv):
        label = ONBEKEND
    if cfg.get("sla_nieuw_over") and "nieuw" in " ".join(
            str(a.get("value", "")) for a in (adv.get("attributes") or []) + (adv.get("extendedAttributes") or [])
            if str(a.get("key", "")).lower() in ("condition", "conditie")).lower().split():
        return False, "conditie nieuw", None, ""
    return True, reden, None, label


def controle_site(cfg, site, status, droogtest, ai=None, opslag=None):
    geleerd = status.setdefault("sites_geleerd", [])
    sleutel_geleerd = site["naam"] + "|categorie"   # na overstap op hele categorie opnieuw leren
    eerste_keer = sleutel_geleerd not in geleerd
    advs, fouten = haal_advertenties(cfg, site, PAGINAS_EERSTE_KEER if eerste_keer else PAGINAS_NORMAAL,
                                   status.setdefault("ankers", {}))
    if not advs:
        log(f"{site['naam']}: geen advertenties opgehaald ({fouten} fouten).")
        return fouten

    # 1. verkopers bijwerken (voor het tellen van advertenties per verkoper)
    for sleutel, adv in advs.items():
        sid, _ = verkoper(adv)
        # alleen advertenties in de categorie Tegels en Klinkers tellen mee
        if sid and adv.get("categoryId") == cfg.get("categorie_tegels_en_klinkers_id", 280):
            status["verkopers"].setdefault(sid, {})[sleutel] = status["verkopers"].get(sid, {}).get(sleutel, nu_ts())

    # 2. nieuwe advertenties beoordelen
    nieuw = [(k, a) for k, a in advs.items() if k not in status["gezien"]]
    verstuurd = 0
    for sleutel, adv in nieuw:
        status["gezien"][sleutel] = nu_ts()
        if eerste_keer:
            continue  # eerste keer: alleen leren, niet melden
        if sleutel in status.setdefault("gemeld", {}) or sleutel in status.setdefault("afgewezen", {}):
            continue
        code = afdruk(adv)
        if code and code in status.setdefault("herplaatst", {}):
            log(f"  overgeslagen (al gemeld onder een ander nummer): {sleutel} {adv.get('title')}")
            continue
        # Mislukte het versturen net, dan niet opnieuw voor een beoordeling betalen
        melden, reden, oordeel, label = _wacht_op_versturen.pop(sleutel, None) or beoordeel(adv, cfg, status, ai, opslag)
        if not melden:
            if oordeel:
                status["afgewezen"][sleutel] = nu_ts()
            log(f"  overgeslagen ({reden}): {sleutel} {adv.get('title')}")
            continue
        log(f"  MELDING {site['naam']} ({reden}): {sleutel} {adv.get('title')}")
        if droogtest:
            if code:
                status["herplaatst"][code] = nu_ts()
            print(bericht(adv, oordeel, label), "\n")
        else:
            try:
                stuur_telegram(bericht(adv, oordeel, label),
                               knoppen=feedback.knoppen(sleutel) if opslag is not None else None, stil=label == ONBEKEND)
                verstuurd += 1
                status["gemeld"][sleutel] = nu_ts()
                if code:
                    status["herplaatst"][code] = nu_ts()
                if opslag is not None:
                    opslag[sleutel] = {
                        "gemeld": nu_ts(), "titel": adv.get("title") or "", "aanbieder": verkoper(adv)[1],
                        "verkoper_id": verkoper(adv)[0], "plaats": (adv.get("location") or {}).get("cityName", ""),
                        "prijs": prijs_tekst(adv), "m2": oordeel["m2"] if oordeel else None,
                        "ai": oordeel["oordeel"] if oordeel else "", "omschrijving": (adv.get("description") or "")[:3000],
                        "link": adv.get("_basis", BASIS_URL) + adv.get("vipUrl", ""), "reacties": {}}
                time.sleep(3.2)  # Telegram staat in een groep 20 berichten per minuut toe
            except Exception as e:
                log(f"  Versturen mislukt: {e}")
                del status["gezien"][sleutel]  # volgende keer opnieuw proberen
                _wacht_op_versturen[sleutel] = (melden, reden, oordeel, label)
    if eerste_keer:
        geleerd.append(sleutel_geleerd)
        log(f"{site['naam']} eerste keer: {len(advs)} advertenties geleerd, nog geen meldingen.")
        if not droogtest and os.environ.get("TELEGRAM_TOKEN"):
            try:
                stuur_telegram(f"✅ Klinkerwachter kijkt nu de hele categorie Tegels en Klinkers door op {site['naam']}.")
            except Exception as e:
                log(f"Startbericht mislukt: {e}")
    else:
        log(f"{site['naam']}: {len(advs)} opgehaald, {len(nieuw)} nieuw, {verstuurd} gemeld.")
    return fouten


def start_ai():
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        log("Geen ANTHROPIC_API_KEY: alleen de snelle regels worden gebruikt.")
        return None
    try:
        import anthropic
        return anthropic.Anthropic(timeout=60.0)
    except Exception as e:
        log(f"AI starten mislukt: {type(e).__name__}")
        return None


def start_opslag(droogtest):
    """Geeft de opgeslagen reacties, of None als knoppen niet mogelijk zijn."""
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    if droogtest or not token:
        return None
    try:
        opslag = feedback.laad(FEEDBACK_PAD, token)
        feedback.bewaar(FEEDBACK_PAD, token, opslag)
        return opslag
    except Exception as e:
        log(f"Opslag van reacties niet beschikbaar, meldingen gaan zonder knoppen: {type(e).__name__}")
        return None


def main():
    cfg = laad_json(CONFIG_PAD, None)
    if cfg is None:
        sys.exit("config.json niet gevonden")
    status = laad_json(STATUS_PAD, {"gezien": {}, "verkopers": {}})
    droogtest = os.environ.get("DROOGTEST") == "1"
    looptijd = float(os.environ.get("LOOP_MINUTEN", "0")) * 60   # 0 = een enkele controle
    pauze = int(os.environ.get("PAUZE_SECONDEN", "120"))
    start = time.time()
    # Een sleutel alleen mag de gewone meldingen niet veranderen: dat moet ook in config.json bewust aan staan
    ai = start_ai() if cfg.get("ai_bij_gewone_meldingen", False) else None
    opslag = start_opslag(droogtest)

    rondes = fouten_rondes = 0
    while True:
        rondes += 1
        log(f"Controle {rondes}")
        tenderned_controle(cfg, status, droogtest)
        bekendmakingen_controle(cfg, status, droogtest)
        fouten = controle(cfg, status, droogtest, rondes, ai, opslag)
        if fouten and fouten >= len(sites(cfg)):
            fouten_rondes += 1
        ruim_status_op(status)
        klaar = time.time() - start + pauze > looptijd
        if opslag is not None:
            feedback.bewaar(FEEDBACK_PAD, os.environ["TELEGRAM_TOKEN"].strip(), opslag)
            verwerk_reacties(status, opslag, 0 if klaar else pauze)
        bewaar_json(STATUS_PAD, status)
        if klaar:
            break
        if opslag is None:
            time.sleep(pauze)

    if fouten_rondes == rondes:
        sys.exit("Marktplaats gaf bij elke opvraging een fout (mogelijk geblokkeerd).")


if __name__ == "__main__":
    main()
