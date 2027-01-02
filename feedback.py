"""
Knoppen onder de Telegram-meldingen en de opslag van de reacties.

De repository is openbaar. Titels, aanbieders, omschrijvingen en reacties staan daarom versleuteld in
feedback.enc. De sleutel wordt afgeleid van TELEGRAM_TOKEN, zodat er geen extra geheim nodig is.
Met /overzicht in de Telegram-groep stuurt de bot alles als CSV-bestand.
"""

import base64
import csv
import hashlib
import io
import json
import os
import time

from beoordeling import REDEN_KNOPPEN, REDENEN

BEWAAR_DAGEN_REACTIE = 730
BEWAAR_DAGEN_ZONDER = 60


def _slot(token):
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"klinkerwachter-feedback|" + token.encode()).digest()))


# Een versleutelde regel per advertentie. Ongewijzigde regels blijven letterlijk gelijk, zodat de
# repository niet bij elke opslag met het hele bestand groeit.
_regels = {}


def laad(pad, token):
    """Een onleesbaar bestand geeft een fout: nooit stil overschrijven met een lege opslag."""
    _regels.clear()
    data = {}
    if os.path.exists(pad):
        slot = _slot(token)
        with open(pad, encoding="ascii") as f:
            for regel in f.read().splitlines():
                sleutel, geheim = regel.split(" ")
                tekst = slot.decrypt(geheim.encode()).decode()
                data[sleutel] = json.loads(tekst)
                _regels[sleutel] = (tekst, geheim)
    return data


def bewaar(pad, token, data):
    nu, slot = int(time.time()), _slot(token)
    for sleutel, v in list(data.items()):
        dagen = BEWAAR_DAGEN_REACTIE if v["reacties"] else BEWAAR_DAGEN_ZONDER
        if v["gemeld"] < nu - dagen * 86400:
            del data[sleutel]
    uit = []
    for sleutel in sorted(data):
        tekst = json.dumps(data[sleutel], ensure_ascii=False, sort_keys=True)
        if _regels.get(sleutel, ("",))[0] != tekst:
            _regels[sleutel] = (tekst, slot.encrypt(tekst.encode()).decode())
        uit.append(f"{sleutel} {_regels[sleutel][1]}\n")
    with open(pad + ".tmp", "w", encoding="ascii") as f:
        f.writelines(uit)
    os.replace(pad + ".tmp", pad)


def knoppen(sleutel, reacties=None, redenen=False):
    """De twee knoppen blijven altijd staan, met de namen erbij, zodat Margo en Robin allebei kunnen reageren."""
    if redenen:
        los = [(r.capitalize(), f"r|{sleutel}|{REDENEN.index(r)}") for r in REDEN_KNOPPEN]
        rijen = [los[i:i + 2] for i in range(0, len(los), 2)] + [[("↩️ Zonder reden", f"t|{sleutel}")]]
    else:
        def tekst(teken, oordeel):
            wie = [r["door"] + (f" ({r['reden']})" if r["reden"] else "") for r in (reacties or {}).values()
                   if r["oordeel"] == oordeel]
            return f"{teken} {oordeel.capitalize()}" + (f": {', '.join(wie)}" if wie else "")
        ja, nee = tekst("👍", "interessant"), tekst("👎", "niet interessant")
        rijen = [[(ja, f"i|{sleutel}"), (nee, f"n|{sleutel}")]] if not reacties else [[(ja, f"i|{sleutel}")], [(nee, f"n|{sleutel}")]]
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in rij] for rij in rijen]}


def verwerk_knop(data, callback, nu=None):
    """Past de opslag aan. Geeft (nieuwe knoppen, korte melding). Ieder heeft een eigen reactie, de laatste telt."""
    actie, sleutel, *rest = (callback.get("data") or "").split("|")
    item = data.get(sleutel)
    if item is None:
        return None, "Deze advertentie staat niet meer in de opslag"
    van = callback.get("from") or {}
    reacties = item["reacties"]
    if actie == "t":
        return knoppen(sleutel, reacties), ""
    reden = None
    if actie == "r":
        if not rest or not rest[0].isdigit() or int(rest[0]) >= len(REDENEN):
            return None, "Onbekende knop"
        reden = REDENEN[int(rest[0])]
    elif actie not in ("i", "n"):
        return None, "Onbekende knop"
    reacties[str(van.get("id", ""))] = {
        "oordeel": "interessant" if actie == "i" else "niet interessant", "reden": reden,
        "door": van.get("first_name") or "onbekend", "tijd": int(nu or time.time())}
    if actie == "n":    # al opgeslagen: een reden kiezen hoeft niet
        return knoppen(sleutel, redenen=True), "Opgeslagen. Kies eventueel een reden"
    return knoppen(sleutel, reacties), "Opgeslagen"


def voorbeelden(data, maximaal=12):
    """Laatste reacties van beide soorten, als tekst voor de AI. Zonder naam van de aanbieder."""
    met = sorted(((r, v) for v in data.values() for r in v["reacties"].values()), key=lambda x: x[0]["tijd"], reverse=True)
    regels = []
    for soort in ("interessant", "niet interessant"):
        for r, v in [x for x in met if x[0]["oordeel"] == soort][:maximaal]:
            reden = f" (reden: {r['reden']})" if r["reden"] else ""
            regels.append(f"- {soort}{reden}: {v['titel'][:100]} | {v['prijs']} | {v['omschrijving'][:150]}")
    return "\n".join(regels)


def als_csv(data):
    uit = io.StringIO()
    w = csv.writer(uit, delimiter=";")
    w.writerow(["advertentienummer", "gemeld op", "titel", "aanbieder", "plaats", "prijs", "m2", "oordeel AI", "reactie",
                "reden", "door", "omschrijving", "link"])

    def veilig(x):     # voorkomt dat Excel tekst van een verkoper als formule uitvoert
        x = "" if x is None else str(x)
        return "'" + x if x[:1] in ("=", "+", "-", "@", "\t", "\r") else x

    for sleutel, v in sorted(data.items(), key=lambda kv: kv[1]["gemeld"]):
        for r in list(v["reacties"].values()) or [{}]:      # een regel per reactie
            w.writerow([veilig(x) for x in (
                sleutel, time.strftime("%d-%m-%Y %H:%M", time.gmtime(v["gemeld"])), v["titel"], v["aanbieder"], v["plaats"],
                v["prijs"], v["m2"], v["ai"], r.get("oordeel"), r.get("reden"), r.get("door"), v["omschrijving"], v["link"])])
    return "\ufeff" + uit.getvalue()
