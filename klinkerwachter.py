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
  RONDES (standaard 1), PAUZE_SECONDEN (standaard 180) - aantal controles per keer draaien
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
PAGINAS_NORMAAL = 2          # 60 nieuwste per zoekwoord per controle
PAGINAS_EERSTE_KEER = 8      # bij de eerste keer meer ophalen om handelaren te leren kennen
VERKOPER_GEHEUGEN_DAGEN = 90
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

def haal_pagina(zoekwoord, offset, cfg):
    params = [
        ("query", zoekwoord),
        ("limit", str(PAGINA_GROOTTE)),
        ("offset", str(offset)),
        ("searchInTitleAndDescription", "true"),
        ("sortBy", "SORT_INDEX"),
        ("sortOrder", "DECREASING"),
        ("viewOptions", "list-view"),
    ]
    if not cfg.get("zoek_ook_buiten_tuin_en_terras", True):
        params.append(("l1CategoryId", str(cfg.get("categorie_tuin_en_terras_id", 1847))))
    url = ZOEK_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def haal_advertenties(cfg, paginas):
    """Geeft een dict itemId -> advertentie, voor alle zoekwoorden samen."""
    alle = {}
    fouten = 0
    for woord in cfg["zoekwoorden"]:
        for p in range(paginas):
            try:
                data = haal_pagina(woord, p * PAGINA_GROOTTE, cfg)
            except Exception as e:  # netwerk- of blokkadefout
                log(f"Fout bij ophalen '{woord}' pagina {p + 1}: {e}")
                fouten += 1
                break
            lijst = data.get("listings") or []
            for adv in lijst:
                if adv.get("itemId"):
                    alle[adv["itemId"]] = adv
            if len(lijst) < PAGINA_GROOTTE:
                break
            time.sleep(random.uniform(1.0, 2.5))  # rustig aan doen
        time.sleep(random.uniform(1.0, 2.5))
    return alle, fouten


# ---------------------------------------------------------------- filters

def tekst(adv):
    return f"{adv.get('title', '')} {adv.get('description', '')}".lower()


def verkoper(adv):
    s = adv.get("sellerInformation") or {}
    return str(s.get("sellerId", "")), (s.get("sellerName") or "").strip()


def is_handelaar(adv, cfg, status):
    sid, naam = verkoper(adv)
    naam_l = naam.lower()
    if sid and int(sid) in set(cfg.get("handelaren_verkopersnummers", [])):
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
    if not any(w.lower() in t for w in cfg["moet_een_van_deze_woorden_bevatten"]):
        return "geen klinkerwoord"
    for w in cfg["sla_over_als_titel_bevat"]:
        if w.lower() in titel:
            return f"titel bevat '{w}'"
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
    link = BASIS_URL + adv.get("vipUrl", "")
    regels = [
        f"🧱 <b>{html.escape(adv.get('title', ''))}</b>",
        f"💶 {html.escape(prijs_tekst(adv))}   📍 {html.escape(plaats)}   👤 {html.escape(naam)}",
    ]
    if attrs:
        regels.append(f"🏷 {html.escape(attrs)}")
    if omschr:
        regels.append(html.escape(omschr))
    regels.append(f'<a href="{html.escape(link)}">👉 Open advertentie</a>')
    return "\n".join(regels)


def stuur_telegram(tekst_html):
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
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


# ---------------------------------------------------------------- hoofdlus

def controle(cfg, status, droogtest):
    eerste_keer = not status["gezien"]
    advs, fouten = haal_advertenties(cfg, PAGINAS_EERSTE_KEER if eerste_keer else PAGINAS_NORMAAL)
    if not advs:
        log(f"Geen advertenties opgehaald ({fouten} fouten).")
        return fouten

    # 1. verkopers bijwerken (voor het tellen van advertenties per verkoper)
    for iid, adv in advs.items():
        sid, _ = verkoper(adv)
        # alleen advertenties in de categorie Tegels en Klinkers tellen mee
        if sid and adv.get("categoryId") == cfg.get("categorie_tegels_en_klinkers_id", 280):
            status["verkopers"].setdefault(sid, {})[iid] = status["verkopers"].get(sid, {}).get(iid, nu_ts())

    # 2. nieuwe advertenties beoordelen
    nieuw = [a for i, a in advs.items() if i not in status["gezien"]]
    verstuurd = 0
    for adv in nieuw:
        iid = adv["itemId"]
        status["gezien"][iid] = nu_ts()
        if eerste_keer:
            continue  # eerste keer: alleen leren, niet melden
        reden = is_relevant(adv, cfg) or is_handelaar(adv, cfg, status)
        if not reden and not is_recent(adv):
            reden = f"niet nieuw ({adv.get('date')})"
        if reden:
            log(f"  overgeslagen ({reden}): {adv.get('title')} – {verkoper(adv)[1]}")
            continue
        log(f"  MELDING: {adv.get('title')} – {verkoper(adv)[1]}")
        if droogtest:
            print(bericht(adv), "\n")
        else:
            try:
                stuur_telegram(bericht(adv))
                verstuurd += 1
                time.sleep(1)
            except Exception as e:
                log(f"  Versturen mislukt: {e}")
                del status["gezien"][iid]  # volgende keer opnieuw proberen
    if eerste_keer:
        log(f"Eerste keer: {len(advs)} advertenties en {len(status['verkopers'])} verkopers geleerd, nog geen meldingen.")
        if not droogtest and os.environ.get("TELEGRAM_TOKEN"):
            try:
                stuur_telegram("✅ Klinkerwachter is gestart. Vanaf nu krijg je hier nieuwe klinker-advertenties van particulieren.")
            except Exception as e:
                log(f"Startbericht mislukt: {e}")
    else:
        log(f"{len(advs)} opgehaald, {len(nieuw)} nieuw, {verstuurd} gemeld.")
    return fouten


def main():
    cfg = laad_json(CONFIG_PAD, None)
    if cfg is None:
        sys.exit("config.json niet gevonden")
    status = laad_json(STATUS_PAD, {"gezien": {}, "verkopers": {}})
    droogtest = os.environ.get("DROOGTEST") == "1"
    rondes = int(os.environ.get("RONDES", "1"))
    pauze = int(os.environ.get("PAUZE_SECONDEN", "180"))

    totaal_fouten = 0
    for r in range(rondes):
        if r:
            time.sleep(pauze)
        log(f"Controle {r + 1}/{rondes}")
        totaal_fouten += controle(cfg, status, droogtest)
        ruim_status_op(status)
        bewaar_json(STATUS_PAD, status)

    if totaal_fouten and totaal_fouten >= rondes * len(cfg["zoekwoorden"]):
        sys.exit("Marktplaats gaf bij elke opvraging een fout (mogelijk geblokkeerd).")


if __name__ == "__main__":
    main()
