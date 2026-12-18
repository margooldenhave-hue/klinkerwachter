#!/usr/bin/env python3
"""
Klinkerwachter - meldt nieuwe Marktplaats-advertenties met (gebakken) klinkers
van particulieren via Telegram.

Werking per controle:
  1. Haalt voor elk zoekwoord de nieuwste advertenties op (zonder in te loggen).
  2. Telt per verkoper hoeveel verschillende advertenties hij heeft; wie er meer dan
     'max_advertenties_per_verkoper' heeft, of op de handelarenlijst staat, wordt overgeslagen.
  3. Slaat betonklinkers, tegels, 'gezocht'-advertenties e.d. over.
  4. Stuurt voor elke nog niet eerder geziene advertentie van vandaag/gisteren een Telegram-bericht.

Omgevingsvariabelen:
  TELEGRAM_TOKEN, TELEGRAM_CHAT_ID  - verplicht om berichten te versturen
  LOOP_MINUTEN (standaard 0 = eenmalig), PAUZE_SECONDEN (standaard 120) - hoe lang en hoe vaak kijken
  DROOGTEST=1 - niets versturen, alleen tonen wat er verstuurd zou worden
"""

import html
import json
import os
import random
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

MAP = os.path.dirname(os.path.abspath(__file__))
CONFIG_PAD = os.path.join(MAP, "config.json")
STATUS_PAD = os.path.join(MAP, "status.json")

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


def haal_advertenties(cfg, site, paginas, gezien=None, drempel=0):
    """Geeft een dict sleutel -> advertentie, voor alle zoekopdrachten van een site samen.
    Bovenaan staan Dagtoppers en een blok oudere advertenties; daarom bladeren we door tot we een
    advertentie tegenkomen die we al kenden EN recent is (advertentienummer boven 'drempel')."""
    alle = {}
    fouten = 0
    for woord in site["zoekopdrachten"]:
        for p in range(paginas if woord else max(paginas, 12)):
            try:
                data = haal_pagina(woord, p * PAGINA_GROOTTE, cfg, site["basis"])
            except Exception as e:  # netwerk- of blokkadefout
                log(f"Fout bij ophalen {site['naam']} '{woord or 'categorie'}' pagina {p + 1}: {e}")
                fouten += 1
                break
            lijst = data.get("listings") or []
            bij = False
            for adv in lijst:
                if adv.get("itemId"):
                    adv["_site"] = site["naam"]
                    adv["_basis"] = site["basis"]
                    adv["_prefix"] = site["prefix"]
                    sleutel = site["prefix"] + adv["itemId"]
                    alle[sleutel] = adv
                    if (gezien is not None and drempel and sleutel in gezien
                            and adv.get("priorityProduct", "NONE") == "NONE"
                            and item_nummer(adv["itemId"]) >= drempel):
                        bij = True
            if len(lijst) < PAGINA_GROOTTE or bij:
                break
            time.sleep(random.uniform(0.8, 1.6))  # rustig aan doen
        time.sleep(random.uniform(0.8, 1.6))
    return alle, fouten


# ---------------------------------------------------------------- filters

def tekst(adv):
    return f"{adv.get('title', '')} {adv.get('description', '')}".lower()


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
    aantal = len(status["verkopers"].get(sid, {}))
    if aantal > cfg.get("max_advertenties_per_verkoper", 2):
        return f"{aantal} advertenties"
    return None


def is_relevant(adv, cfg):
    t = tekst(adv)
    titel = (adv.get("title") or "").lower()
    in_categorie = adv.get("categoryId") == cfg.get("categorie_tegels_en_klinkers_id", 280)
    if not in_categorie and not any(w.lower() in t for w in cfg["moet_een_van_deze_woorden_bevatten"]):
        return "geen klinkerwoord (andere categorie)"
    for w in cfg["sla_over_als_titel_bevat"]:
        if w.lower() in titel:
            return f"titel bevat '{w}'"
    for w in cfg.get("sla_over_als_tekst_bevat", []):
        if w.lower() in t:
            return f"tekst bevat '{w}'"
    if cfg.get("sla_nieuw_over", True):
        for a in (adv.get("attributes") or []) + (adv.get("extendedAttributes") or []):
            if str(a.get("key", "")).lower() in ("condition", "conditie") and str(a.get("value", "")).lower().startswith("nieuw"):
                return "conditie nieuw"
    klinker_in_titel = any(w.lower() in titel for w in cfg.get("klinkerwoorden_in_titel", []))
    if not klinker_in_titel:
        for w in cfg.get("sla_over_tenzij_klinker_in_titel", []):
            if w.lower() in titel:
                return f"titel bevat '{w}' (zonder klinkerwoord)"
    return None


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
    if getallen and max(getallen) < minimaal:
        return f"maar {max(getallen):g} m²"
    if be_site and not getallen:
        return f"geen oppervlakte vermeld (minimaal {minimaal} m² voor Belgie)"
    return None


def is_recent(adv):
    d = (adv.get("date") or "").strip().lower()
    return d in ("vandaag", "gisteren") or d == ""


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


def bericht(adv):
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
    if attrs:
        regels.append(f"🏷 {html.escape(attrs)}")
    if omschr:
        regels.append(html.escape(omschr))
    regels.append(f'<a href="{html.escape(link)}">👉 Open advertentie</a>')
    return "\n".join(regels)


def stuur_telegram(tekst_html, chat=None):
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat = (chat or os.environ.get("TELEGRAM_CHAT_ID", "")).strip()
    if not token or not chat:
        raise RuntimeError("TELEGRAM_TOKEN of TELEGRAM_CHAT_ID ontbreekt")
    data = urllib.parse.urlencode({
        "chat_id": chat,
        "text": tekst_html,
        "parse_mode": "HTML",
        "disable_web_page_preview": "false",
    }).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=30) as r:
        antwoord = json.loads(r.read().decode())
    if not antwoord.get("ok"):
        raise RuntimeError(f"Telegram-fout: {antwoord}")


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

def controle(cfg, status, droogtest, ronde=1):
    """Elke ronde: de hele categorie Tegels en Klinkers (nieuwste eerst).
    Elke 'zoekwoorden_elke_n_rondes' rondes ook de zoekwoorden over heel de site,
    voor advertenties die in een andere categorie zijn geplaatst."""
    totaal_fouten = 0
    n = max(1, int(cfg.get("zoekwoorden_elke_n_rondes", 5)))
    for site in sites(cfg):
        site["zoekopdrachten"] = [None] + (site["zoekwoorden"] if (ronde - 1) % n == 0 else [])
        totaal_fouten += controle_site(cfg, site, status, droogtest)
    return totaal_fouten


def controle_site(cfg, site, status, droogtest):
    geleerd = status.setdefault("sites_geleerd", [])
    sleutel_geleerd = site["naam"] + "|categorie"   # na overstap op hele categorie opnieuw leren
    eerste_keer = sleutel_geleerd not in geleerd
    hoogste = status.setdefault("hoogste_nummer", {})
    vorige = hoogste.get(site["naam"], 0)
    drempel = vorige - 60000 if vorige else 0   # ca. 2-3 uur aan advertentienummers terug
    advs, fouten = haal_advertenties(cfg, site, PAGINAS_EERSTE_KEER if eerste_keer else PAGINAS_NORMAAL,
                                   None if eerste_keer else status["gezien"], drempel)
    if advs:
        hoogste[site["naam"]] = max([vorige] + [item_nummer(a.get("itemId")) for a in advs.values()])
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
        reden = is_relevant(adv, cfg) or te_klein(adv, cfg) or is_handelaar(adv, cfg, status)
        if not reden and not is_recent(adv):
            reden = f"niet nieuw ({adv.get('date')})"
        if reden:
            log(f"  overgeslagen ({reden}): {adv.get('title')} – {verkoper(adv)[1]}")
            continue
        log(f"  MELDING {site['naam']}: {adv.get('title')} – {verkoper(adv)[1]}")
        if droogtest:
            print(bericht(adv), "\n")
        else:
            try:
                stuur_telegram(bericht(adv))
                verstuurd += 1
                time.sleep(1)
            except Exception as e:
                log(f"  Versturen mislukt: {e}")
                del status["gezien"][sleutel]  # volgende keer opnieuw proberen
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


def main():
    cfg = laad_json(CONFIG_PAD, None)
    if cfg is None:
        sys.exit("config.json niet gevonden")
    status = laad_json(STATUS_PAD, {"gezien": {}, "verkopers": {}})
    droogtest = os.environ.get("DROOGTEST") == "1"
    looptijd = float(os.environ.get("LOOP_MINUTEN", "0")) * 60   # 0 = een enkele controle
    pauze = int(os.environ.get("PAUZE_SECONDEN", "120"))
    start = time.time()

    rondes = fouten_rondes = 0
    while True:
        rondes += 1
        log(f"Controle {rondes}")
        tenderned_controle(cfg, status, droogtest)
        bekendmakingen_controle(cfg, status, droogtest)
        fouten = controle(cfg, status, droogtest, rondes)
        if fouten and fouten >= len(sites(cfg)):
            fouten_rondes += 1
        ruim_status_op(status)
        bewaar_json(STATUS_PAD, status)
        if time.time() - start + pauze > looptijd:
            break
        time.sleep(pauze)

    if fouten_rondes == rondes:
        sys.exit("Marktplaats gaf bij elke opvraging een fout (mogelijk geblokkeerd).")


if __name__ == "__main__":
    main()
