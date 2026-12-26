#!/usr/bin/env python3
"""Beoordeelt bestaande advertenties op nummer en toont het oordeel. Verstuurt en bewaart niets.
Gebruik: python proef.py m2480917251 m2479712072"""

import html
import re
import sys
import time

import beoordeling
import klinkerwachter as kw


def meta(pagina, naam):
    m = (re.search(rf'<meta[^>]+(?:property|name)="{naam}"[^>]+content="([^"]*)"', pagina)
         or re.search(rf'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="{naam}"', pagina))
    return html.unescape(m.group(1)) if m else ""


def main(nummers):
    ai = kw.start_ai()
    if not ai:
        sys.exit("ANTHROPIC_API_KEY ontbreekt")
    verbruik = {}
    for nr in nummers:
        try:
            pagina = kw.haal_bytes(f"https://link.marktplaats.nl/{nr}").decode("utf-8", "replace")
            pad = re.search(rf'marktplaats\.nl(/v/[^"?]*{nr}[^"?]*)', pagina)
            adv = {"title": meta(pagina, "og:title"), "vipUrl": pad.group(1) if pad else "",
                   "description": beoordeling.volledige_omschrijving(pagina, meta(pagina, "og:description"))}
            adv["categoryId"] = 280 if "/tegels-en-klinkers/" in adv["vipUrl"] else 0
            if not adv["title"]:
                print(f"{nr}: advertentie niet leesbaar of verlopen")
                continue
            stap, reden = beoordeling.lokaal(adv, kw.laad_json(kw.CONFIG_PAD, {}))
            if stap == "weg":
                print(f"{nr}: WEG door snelle regels ({reden}): {adv['title']}")
                continue
            foto = meta(pagina, "og:image")
            blok = beoordeling.foto_blok(kw.haal_bytes(foto)) if foto else None
            o = beoordeling.met_ai(ai, beoordeling.advertentie_tekst(adv, "zie omschrijving", adv["description"], []),
                                   [blok] if blok else [], verbruik=verbruik)
            print(f"{nr}: {o['oordeel'].upper()} ({o['aanbieder']}, {o['reden_afwijzing'] or o['materiaal']}): {adv['title']} | {o['motivatie']}")
        except Exception as e:
            print(f"{nr}: mislukt ({type(e).__name__})")
        time.sleep(1.5)
    print("Verbruik:", verbruik)


if __name__ == "__main__":
    main([n for n in sys.argv[1:] if re.fullmatch(r"[am]\d+", n)])
