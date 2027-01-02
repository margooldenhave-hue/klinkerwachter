"""Test zonder internet: python -m pytest tests"""
import json
import os
import sys
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import beoordeling
import feedback
import klinkerwachter as kw

CFG = json.load(open(kw.CONFIG_PAD, encoding="utf-8"))
TK = "tuin-en-terras/tegels-en-klinkers"

# De 28 meldingen die Margo niet had willen krijgen: nummer, categorie, titel (uit de link van de advertentie).
# 'weg' = snelle regels volstaan; 'ai' = de titel alleen is niet genoeg.
ONGEWENST = [
    ("m2436069019", "doe-het-zelf-en-verbouw/vloerdelen-en-plavuizen", "natuursteen vloeren bourgondische dallen waaltjes tegels", "ai"),
    ("m2478230212", "doe-het-zelf-en-verbouw/metselstenen", "gebakken klinker waal dikformaat rood bruin", "ai"),
    ("m2479374111", "doe-het-zelf-en-verbouw/metselstenen", "1 actie actie toppersssss metselstenen", "weg"),
    ("m2479401487", TK, "varkensroosters", "weg"),
    ("m2479169845", TK, "mbi patioblokken strak antraciet 60x15x15 cm 40 stuks", "weg"),
    ("m2479504378", TK, "uitstekende electrische grasmaaier", "weg"),
    ("m2479672621", "doe-het-zelf-en-verbouw/metselstenen", "voorradig wienerberger metselstenen df ws optima", "weg"),
    ("m2479761218", "tuin-en-terras/zitmaaiers", "john deere zitmaaier", "weg"),
    ("m2479762403", "doe-het-zelf-en-verbouw/metselstenen", "metselstenen waal dikformaat 175 p pak 15 400st", "weg"),
    ("m2438128908", TK, "in en verkoop van oude bouwmaterialen stenen dakpan enz", "weg"),
    ("m2480225694", "dieren-en-toebehoren/paarden-en-pony-s-hoofdstellen-en-tuigage", "zadelkar", "weg"),
    ("m2480168858", TK, "nieuw 32 m2 gekloven blauwe hardsteen klinkers 20x5x5 cm", "ai"),
    ("m2480236299", "tuin-en-terras/tuinhekken-en-hekwerk", "klinker klem rek knikmops", "weg"),
    ("m2480411887", "tuin-en-terras/terrasdelen-en-vlonders", "6 5m2 nieuwe waaljes auxo over", "ai"),
    ("m2480433429", TK, "keerwanden", "weg"),
    ("m2480381486", TK, "matom richtijzer mtrij", "weg"),
    ("m1566142787", "doe-het-zelf-en-verbouw/overige-doe-het-zelf-en-verbouw", "gebakken 7 duimers dikformaat klinkers grote partijen", "ai"),
    ("m2480430477", "doe-het-zelf-en-verbouw/gereedschap-handgereedschap", "robuuste stratenmakershamer straathamer", "weg"),
    ("m2448956284", "zakelijke-goederen/machines-en-bouw-overig", "puinbreker aftakas aangedreven", "weg"),
    ("m2480446852", "tuin-en-terras/hand-tuingereedschap", "matom klinkertrekker mtpbl", "weg"),
    ("m2480487945", TK, "marlux antraciet stenen 20x30 5m2 restant", "weg"),
    ("m2480722022", TK, "matom steentrekker mtpbl", "weg"),
    ("m2480738028", TK, "extra hard gebakken kleiklinkers per m2", "ai"),
    ("m2480772942", TK, "tuinman tuinservice", "weg"),
    ("m2480773336", TK, "tuinman tuinservice", "weg"),
    ("m2480853942", TK, "stalen t profiel tee ijzer 25x25x3 mm", "weg"),
    ("m1276866556", "diensten-en-vakmensen/tuinmannen-en-stratenmakers", "psk bestratingen en tuinaanleg", "weg"),
    ("m2480890560", "doe-het-zelf-en-verbouw/transportwagens", "giant stenen klem giant sluiting", "weg"),
]

# De goede voorbeelden van Margo: nummer, categorie, titel, kern van de omschrijving
GOED = [
    ("m2444204113", TK, "Te koop oud gebakken dikformaat", "partij, prijs in overleg"),
    ("m2480692302", TK, "Klinkers 55 meter", "gratis"),
    ("m2480272995", TK, "Ca 48 m2 stenen waalformaat", "op pallets, doe een bod"),
    ("dyon-arends", TK, "Gebakken waaltjes 35 m2 op pallet", ""),
    ("m2478565694", TK, "120m2 authentieke kasseien uit belgie", "natuursteen, van een kerkplein, gratis"),
    ("m2479817595", TK, "Waaltjes", "circa 75 m2, 35 euro per m2"),
    ("m2479500857", "tuin-en-terras/grind-keien-en-split", "7 gebakken straatklinkers", "70 m2, gerooid, liggen op een hoop"),
    ("m2442756138", TK, "Oude gebakken keiformaat klinkers ca 825m2", "beschikbaar in het voorjaar"),
    ("m2443270651", TK, "Gebruikte klinkers voor terras of oprit", ""),
    ("m2467082681", TK, "Gebruikte gebakken waalformaat klinkers voor terras of oprit", "200 m2"),
    ("m2477961751", TK, "Ongeveer 140 m2 klinkers gratis op te halen", "zelf ontstraten"),
    ("m2467757820", TK, "Oud gebakken dikformaat", "ongeveer 375 m2"),
    ("m2480917251", TK, "Ca 65m2 oud gebakken waaltjes 5 duimers klinkers op pallets", ""),
    ("m2482358598", TK, "Mooie gebruikte gebakken klinkers", "ideaal voor oprit of terras, moeten nog uitgehaald worden, ca. 110 m2"),
    ("m2479712072", TK, "Oudenallen klinkers dikformaat ca 20m2", "in bigbags en op 1 pallet"),
]

# Bedachte voorbeelden van partijen die nooit door de snelle regels mogen sneuvelen: titel, omschrijving, categorie
GEWENST = [
    ("Oude waaltjes en betontegels, eigen oprit", "200 m2 waaltjes, zelf weghalen", TK),
    ("Oprit moet weg, gratis stenen", "oude rode stenen 80 m2, zelf uitbreken", "tuin-en-terras/overige-tuin-en-terras"),
    ("Klinkers in halfsteensverband", "oude gebakken stenen", TK),
    ("Betonstenen gratis afhalen", "Het zijn denk ik gebakken klinkers van de oude oprit", TK),
    ("Bakstenen van terras", "liggen er nog in, ongeveer 40 m2", "doe-het-zelf-en-verbouw/metselstenen"),
    ("Partij oude straatstenen", "", "doe-het-zelf-en-verbouw/overige-doe-het-zelf-en-verbouw"),
    ("Klinkers met gratis klinkertrekker", "60 m2", TK),
    ("Boerenklinkers erf", "vrijgekomen bij verbouwing", TK),
    ("Tegels en stenen gratis", "tuin wordt opnieuw aangelegd, waaltjes en tegels", TK),
    ("Kei formaat 300 m2", "", TK),
    ("Stratenmaker heeft partij stenen over", "van een klus", "diensten-en-vakmensen/tuinmannen-en-stratenmakers"),
]


def adv(titel, omschrijving="", cat=TK, nr="m9", **extra):
    return {"itemId": nr, "title": titel, "description": omschrijving, "vipUrl": f"/v/{cat}/{nr}-x", "date": "Vandaag",
            "categoryId": 280 if cat == TK else 999, "sellerInformation": {"sellerId": 77, "sellerName": "Jan"},
            "location": {"cityName": "Lochem"}, "priceInfo": {"priceType": "FIXED", "priceCents": 40000},
            "_basis": "https://www.marktplaats.nl", "_prefix": "", "_site": "Marktplaats", **extra}


def oordeel(**extra):
    return {"aangeboden_product": "klinkers", "materiaal": "gebakken", "gebruikt": "gebruikt", "m2": 80,
            "prijs_geldt_voor": "hele partij", "verwijderen": "ligt er nog in", "aanbieder": "particulier",
            "oordeel": "interessant", "reden_afwijzing": None, "motivatie": "Oude gebakken klinkers van een oprit.", **extra}


class NepAI:
    """Doet alsof hij Claude is en bewaart de vraag."""
    def __init__(self, antwoord=None, stop="end_turn", fout=None):
        self.antwoord, self.stop, self.fout, self.vragen = antwoord or oordeel(), stop, fout, []
        self.messages = self

    def create(self, **vraag):
        self.vragen.append(vraag)
        if self.fout:
            raise self.fout
        return types.SimpleNamespace(stop_reason=self.stop, usage=types.SimpleNamespace(input_tokens=3000, output_tokens=400), content=[
            types.SimpleNamespace(type="thinking"), types.SimpleNamespace(type="text", text=json.dumps(self.antwoord))])


def nieuwe_status():
    return {"gezien": {}, "verkopers": {}, "gemeld": {}}


@pytest.fixture(autouse=True)
def geen_internet(monkeypatch):
    monkeypatch.setattr(kw.time, "sleep", lambda s: None)
    monkeypatch.setattr(kw, "haal_bytes", lambda url: b"\xff\xd8\xff foto" if "foto" in url else b"<html></html>")


@pytest.mark.parametrize("nr,cat,titel,verwacht", ONGEWENST)
def test_ongewenst(nr, cat, titel, verwacht):
    stap, reden = beoordeling.lokaal(adv(titel, cat=cat, nr=nr), CFG)
    assert (stap == "weg") == (verwacht == "weg"), reden


@pytest.mark.parametrize("titel,omschrijving,cat", GEWENST)
def test_gewenst_blijft(titel, omschrijving, cat):
    for ai in (None, NepAI()):
        melden, reden, _, _ = kw.beoordeel(adv(titel, omschrijving, cat), CFG, nieuwe_status(), ai, {})
        assert melden, reden


@pytest.mark.parametrize("nr,cat,titel,omschrijving", GOED)
def test_goede_voorbeelden(nr, cat, titel, omschrijving):
    stenen = [{"key": "material", "value": "Beton"}, {"key": "condition", "value": "Zo goed als nieuw"}]
    for ai in (None, NepAI()):
        assert kw.beoordeel(adv(titel, omschrijving, cat, nr, attributes=stenen), CFG, nieuwe_status(), ai, {})[0]


def test_foute_voorbeelden_zonder_ai():
    """Zolang er geen AI is, komen er van de 28 nog 3 door."""
    extra = {"m2480487945": {"attributes": [{"value": "Beton"}, {"value": "Nieuw"}]},
             "m1566142787": {"sellerInformation": {"sellerId": 3, "sellerName": "Klinkerduijn"}}}
    door = {nr for nr, cat, titel, _ in ONGEWENST
            if kw.beoordeel(adv(titel, "", cat, nr, **extra.get(nr, {})), CFG, nieuwe_status(), None, {})[0]}
    assert door == {"m2436069019", "m2478230212", "m2480738028"}


@pytest.mark.parametrize("titel", ["Oude klinkers, wij krijgen nieuwe", "Klinkers over door nieuwe oprit", "Klinkers zo goed als nieuw"])
def test_nieuw_in_context(titel):
    assert kw.beoordeel(adv(titel), CFG, nieuwe_status(), None, {})[0]


def test_melding_zonder_ai():
    t = kw.bericht(adv("Klinkers 80 m2", "zelf uitbreken"))
    assert "📐 80 m²" in t and "ligt er nog in" in t and "💡" not in t and "per m²" not in t
    t = kw.bericht(adv("Klinkers 80 m2", "of 40 m2, op pallets"))
    assert "📐" not in t and "al opgebroken" in t


def test_bedrijf_en_vaste_adverteerder_niet_uitgesloten():
    status = {**nieuwe_status(), "verkopers": {"77": {f"m{i}": 1 for i in range(9)}}}
    ai = NepAI()
    assert kw.beoordeel(adv("Klinkers", "over van een project"), CFG, status, ai, {})[0]
    assert "9 advertenties" in ai.vragen[0]["messages"][0]["content"][-1]["text"]
    assert kw.beoordeel(adv("Oude waaltjes"), CFG, status, None, {})[3] == ""      # negen advertenties: particulier kan ook
    status["verkopers"]["77"]["m10"] = 1
    assert kw.beoordeel(adv("Klinkers"), CFG, status, None, {})[3] == "Mogelijk een handelaar"
    be = {"_site": "2dehands.be", "_prefix": "be:", "sellerInformation": {"sellerId": 5, "sellerName": "Peeters Bouw BV"}}
    assert kw.beoordeel(adv("Oude klinkers 200 m2", **be), CFG, nieuwe_status(), ai, {})[0]
    assert not kw.beoordeel(adv("Oude klinkers 60 m2", **be), CFG, nieuwe_status(), ai, {})[0]    # minimaal 100 m2


def test_afgewezen_en_mislukt_versturen_kosten_maar_een_keer(monkeypatch):
    monkeypatch.setattr(kw, "haal_advertenties", lambda *a: ({"m9": adv("Oude klinkers")}, 0))
    for antwoord, versturen_lukt in ((oordeel(oordeel="niet interessant"), True), (oordeel(), False)):
        def stuur(*a, **k):
            if not versturen_lukt:
                raise RuntimeError("storing")
        monkeypatch.setattr(kw, "stuur_telegram", stuur)
        ai, status = NepAI(antwoord), {**nieuwe_status(), "sites_geleerd": ["Marktplaats|categorie"]}
        for _ in range(3):
            status["gezien"].clear()
            kw.controle_site(CFG, {"naam": "Marktplaats"}, status, False, ai, {})
        assert len(ai.vragen) == 1
        assert status["ai_verbruik"][time.strftime("%Y-%m")]["aantal"] == 1
        assert "$0,00" in kw.kosten_tekst(status)
        kw._wacht_op_versturen.clear()


def test_ai_wijst_af_en_storing_meldt_toch():
    nee = NepAI(oordeel(oordeel="niet interessant", reden_afwijzing="verkeerd materiaal"))
    assert not kw.beoordeel(adv("Klinkers"), CFG, nieuwe_status(), nee, {})[0]
    for kapot in (NepAI(fout=RuntimeError("x")), NepAI(stop="max_tokens"), NepAI(stop="refusal")):
        melden, _, o, label = kw.beoordeel(adv("Klinkers"), CFG, nieuwe_status(), kapot, {})
        assert melden and o is None and "storing" in label


def test_daglimiet():
    ai, status = NepAI(), nieuwe_status()
    cfg = {**CFG, "ai_maximaal_per_dag": 1}
    kw.beoordeel(adv("Klinkers"), cfg, status, ai, {})
    assert "daglimiet" in kw.beoordeel(adv("Klinkers"), cfg, status, ai, {})[3]
    assert len(ai.vragen) == 1


def test_handelaar_alleen_bij_dringend():
    h = {"sellerInformation": {"sellerId": 1, "sellerName": "Kouwenhoven Materialen"}}
    assert not kw.beoordeel(adv("Klinkers", "200 m2", **h), CFG, nieuwe_status(), NepAI(), {})[0]
    assert kw.beoordeel(adv("Klinkers", "Moet deze week weg", **h), CFG, nieuwe_status(), NepAI(), {})[0]
    eigen = {"sellerInformation": {"sellerId": 1, "sellerName": "Klinkerhof"}}
    assert not kw.beoordeel(adv("Klinkers", "moet weg", **eigen), CFG, nieuwe_status(), NepAI(), {})[0]


def test_vraag_aan_ai_bevat_fotos_en_hele_tekst(monkeypatch):
    lang = "Oude klinkers van onze oprit, ongeveer 80 m2. Ze liggen er nog in en u mag ze zelf weghalen & meenemen."
    pagina = '<script>window.__CONFIG__ = {"a":' + json.dumps(lang.replace("&", "&amp;") + "\nTweede regel.") + '}</script>'
    monkeypatch.setattr(kw, "haal_bytes", lambda u: b"\xff\xd8\xff" if "foto" in u else pagina.encode())
    ai = NepAI()
    kw.beoordeel(adv("Klinkers", lang[:60] + "...", imageUrls=["//img/foto1", "//img/foto2"]), CFG, nieuwe_status(), ai, {})
    inhoud = ai.vragen[0]["messages"][0]["content"]
    assert [b["type"] for b in inhoud] == ["image", "image", "text"]
    assert "zelf weghalen & meenemen. Tweede regel." in inhoud[-1]["text"]


def test_melding():
    t = kw.bericht(adv("Klinkers <oud>"), oordeel())
    assert "📐 80 m²" in t and "€ 5,00 per m²" in t and "ligt er nog in" in t and "&lt;oud&gt;" in t and "💡" in t
    assert "Twijfel" in kw.bericht(adv("K"), oordeel(oordeel="twijfel", m2=None))


def test_geen_dubbele_melding_na_omhoogplaatsen(monkeypatch):
    verstuurd = []
    monkeypatch.setattr(kw, "stuur_telegram", lambda t, chat=None, knoppen=None, stil=False: verstuurd.append(knoppen))
    monkeypatch.setattr(kw, "haal_advertenties", lambda *a: ({"m9": adv("Oude klinkers")}, 0))
    status, opslag = nieuwe_status(), {}
    status["sites_geleerd"] = ["Marktplaats|categorie"]
    site = {"naam": "Marktplaats"}
    kw.controle_site(CFG, site, status, False, NepAI(), opslag)
    status["gezien"].clear()   # na 30 dagen vergeet 'gezien' het nummer
    kw.controle_site(CFG, site, status, False, NepAI(), opslag)
    assert len(verstuurd) == 1 and opslag["m9"]["aanbieder"] == "Jan"


def melding(gemeld=None):
    return {"gemeld": gemeld or int(time.time()), "titel": "=Klinkers", "aanbieder": "Jan", "verkoper_id": "77", "plaats": "Lochem",
            "prijs": "€ 1", "m2": 5, "ai": "interessant", "omschrijving": "geheime tekst", "link": "https://x", "reacties": {}}


def test_knoppen_opslag_en_overzicht(tmp_path):
    data, pad = {"m9": melding(), "m8": melding()}, str(tmp_path / "f.enc")
    wie, margo = {"from": {"id": 1, "first_name": "Robin"}}, {"from": {"id": 2, "first_name": "Margo"}}
    toetsen, _ = feedback.verwerk_knop(data, {"data": "n|m9", **wie})
    knoppen = [k for rij in toetsen["inline_keyboard"] for k in rij]
    assert len(knoppen) == len(beoordeling.REDEN_KNOPPEN) + 1
    assert all(len(k["callback_data"]) <= 64 for k in knoppen)
    assert beoordeling.REDENEN[:8] == ["verkeerd materiaal", "stenenhandelaar of concurrent", "te kleine partij", "te duur", "te ver weg",
                                       "onvoldoende kwaliteit", "gereedschap, machine of dienst", "overig"]
    assert all(len(k["callback_data"].encode()) <= 64 for rij in toetsen["inline_keyboard"] for k in rij)
    feedback.verwerk_knop(data, {"data": "r|m9|3", **wie})
    toetsen, _ = feedback.verwerk_knop(data, {"data": "i|m9", **margo})
    assert [r["oordeel"] for r in data["m9"]["reacties"].values()] == ["niet interessant", "interessant"]
    assert [rij[0]["text"] for rij in toetsen["inline_keyboard"]] == ["👍 Interessant: Margo", "👎 Niet interessant: Robin (te duur)"]
    assert "te duur" in feedback.voorbeelden(data) and "Jan" not in feedback.voorbeelden(data)
    feedback.bewaar(pad, "token", data)
    eerste = open(pad).read()
    assert "geheime" not in eerste and feedback.laad(pad, "token") == data
    data["m8"]["m2"] = 6
    feedback.bewaar(pad, "token", data)
    assert eerste.splitlines()[1] == open(pad).read().splitlines()[1]   # m9 is niet gewijzigd
    with pytest.raises(Exception):
        feedback.laad(pad, "andere sleutel")
    assert "'=Klinkers" in feedback.als_csv(data)
    assert feedback.verwerk_knop(data, {"data": "i|m404"})[0] is None


def test_reacties_alleen_uit_eigen_groep(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100")
    monkeypatch.setenv("TELEGRAM_TOKEN", "t")
    monkeypatch.setattr(kw, "FEEDBACK_PAD", str(tmp_path / "f.enc"))
    knop = lambda n, chat: {"update_id": n, "callback_query": {"id": "1", "data": "i|m9", "from": {"first_name": "A"},
                                                               "message": {"message_id": 5, "chat": {"id": chat}}}}
    wachtrij, gedaan = [[knop(1, -999)], [knop(2, -100)]], []

    def nep(methode, wachten=30, **velden):
        gedaan.append(methode)
        if methode == "answerCallbackQuery":
            raise RuntimeError("te laat")
        return wachtrij.pop(0) if methode == "getUpdates" else {}
    monkeypatch.setattr(kw, "telegram", nep)
    status, opslag = {}, {"m9": melding()}
    kw.verwerk_reacties(status, opslag, 0)
    assert not opslag["m9"]["reacties"] and status["telegram_offset"] == 2
    kw.verwerk_reacties(status, opslag, 0)
    assert opslag["m9"]["reacties"][""]["oordeel"] == "interessant" and gedaan[-1] == "editMessageReplyMarkup"


def test_bekende_advertentie_in_bovenste_blok_stopt_bladeren_niet(monkeypatch):
    """Eerder bleef de rest van de lijst soms uren onzichtbaar en kwamen de meldingen daarna in één keer."""
    monkeypatch.setattr(kw.time, "sleep", lambda s: None)
    blok = [1000 + i for i in range(60)] + [8990]              # oud blok bovenaan, met één recente bekende erin
    chronologisch = list(range(9000, 8600, -1))
    lijst = blok + chronologisch
    opgehaald = []

    def pagina(woord, offset, cfg, basis):
        opgehaald.append(offset)
        return {"listings": [{"itemId": f"m{n}"} for n in lijst[offset:offset + kw.PAGINA_GROOTTE]]}

    monkeypatch.setattr(kw, "haal_pagina", pagina)
    site = {"naam": "Marktplaats", "basis": "", "prefix": "", "zoekopdrachten": [None]}
    ankers = {}
    kw.haal_advertenties(CFG, site, 5, ankers)
    assert len(ankers["Marktplaats|categorie"]) == kw.ANKERS

    lijst[61:61] = [9003, 9002, 8500]                          # drie nieuwe, waarvan één laat vrijgegeven
    opgehaald.clear()
    gevonden, _ = kw.haal_advertenties(CFG, site, 5, ankers)
    assert {"m9003", "m9002", "m8500"} <= set(gevonden)
    assert len(opgehaald) <= 4                                 # en niet onnodig ver doorbladeren
    assert ankers["Marktplaats|categorie"][0] == 9003


@pytest.mark.parametrize("titel", ["Groep 3 schrijven Klinkers schrijfschrift", "Fugensanierung & Klinker neu verfugen",
                                   "Klinkers bkk", "Gebruikte koppelstones", "Trekker Genkinger Hubtex"])
def test_ruis_uit_het_logboek(titel):
    assert not kw.beoordeel(adv(titel), CFG, nieuwe_status(), None, {})[0]


@pytest.mark.parametrize("titel,naam", [("Oud gebakken waaltjes", "HEDOWA"), ("Dikformaat rood", "De Klinker Sierbestrating")])
def test_vaste_handelaren(titel, naam):
    assert not kw.beoordeel(adv(titel, sellerInformation={"sellerId": 5, "sellerName": naam}), CFG, nieuwe_status(), None, {})[0]


def test_herplaatste_advertentie_maar_een_keer(monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN", "x")
    monkeypatch.setattr(kw.time, "sleep", lambda s: None)
    verstuurd = []
    monkeypatch.setattr(kw, "stuur_telegram", lambda tekst, **k: verstuurd.append(tekst))
    status = nieuwe_status()
    site = {"naam": "Marktplaats", "basis": "", "prefix": "", "zoekopdrachten": [None]}
    zelfde = {"m1": adv("50 m2 klinkers", nr="m1"), "m2": adv("50 m2 klinkers", nr="m2")}
    lager = {"m3": adv("50 m2 klinkers", nr="m3", priceInfo={"priceType": "FIXED", "priceCents": 20000})}
    for lijst in (zelfde, lager):
        monkeypatch.setattr(kw, "haal_advertenties", lambda *a, lijst=lijst: (lijst, 0))
        kw.controle_site(CFG, site, status, False)
    assert len(verstuurd) == 2      # de herhaling niet, de prijsverlaging wel


@pytest.mark.parametrize("titel", ["Tuinbestrating – Scherpe prijzen & complete aanleg!", "Stelcon platen", "schellevis dikformaat",
                                   "8 grijze stapstenen voor in de tuin", "MBI GeoBasic klinkers antraciet – 400 stuks",
                                   "Bkk 45 m2 grijs", "Opsluit band 9 stuks grijs"])
def test_ruis_eind_december(titel):
    assert not kw.beoordeel(adv(titel), CFG, nieuwe_status(), None, {})[0]


@pytest.mark.parametrize("titel", ["Partij BKK klinkers, waaltjes en tegels (gebruikt)", "25m2 oud gebakken waaltjes 5 duimer",
                                   "Betonklinker & kleiklinker: zwarte klinker"])
def test_gemengde_partij_blijft(titel):
    assert kw.beoordeel(adv(titel), CFG, nieuwe_status(), None, {})[0]


def test_gemiste_advertentie_van_een_paar_dagen_terug():
    dag = lambda n: (kw.datetime.now() - kw.timedelta(days=n))
    tekst = lambda d: f"{d.day} {kw.MAANDEN[d.month - 1]} {d:%y}"
    # Oeffelt (m2482358598): kenmerk zegt 5 tot 10 m2, de tekst 110 m2
    oeffelt = dict(omschrijving="Moeten nog uitgehaald worden, ca. 110 m2", attributes=[{"value": "5 tot 10 m²"}])
    assert kw.beoordeel(adv("Mooie gebruikte gebakken klinkers", date=tekst(dag(3)), **oeffelt), CFG, nieuwe_status(), None, {})[0]
    assert not kw.is_recent({"date": tekst(dag(30))})
    assert not kw.is_recent({"date": "iets anders"})


@pytest.mark.parametrize("titel,tekst,melden", [("Kasseien gratis", "", True), ("Belgische porfier kasseien", "", True),
                                                ("Oude klinkers", "ongeveer 150 m2", True), ("Oude klinkers", "ongeveer 40 m2", False),
                                                ("Stokke Xplory kinderwagen", "rijdt fijn op kasseien", False),
                                                ("Postkaart Mechelen oude huizen poortje kasseien", "", False),
                                                ("SDV Grond - en Afbraakwerken, klinkers", "", False)])
def test_belgie_zonder_oppervlakte(titel, tekst, melden):
    a = adv(titel, tekst, TK if "Stokke" not in titel and "Postkaart" not in titel else "overig/x", _site="2dehands.be")
    assert kw.beoordeel(a, CFG, nieuwe_status(), None, {})[0] == melden


@pytest.mark.parametrize("titel,tekst,melden", [
    # Uit de proef met echte advertenties van 1 januari 2027
    ("Opzoek naar een ervaren stratermaker", "20 m2 bestrating", False),
    ("gratis tuintegels", "+/- 70m2 aan gebakken klinkers en 10m beton tegels", True),
    ("Gratis:  200 rode tuintegels 30x30cm", "Ideaal voor wie zijn tuin of terras wil bestraten", False),
    ("Grindtegels 60x40x6 (100 stuks)", "staan opgestapeld aan begin van oprit", False),
    ("28 Oudhollandse schellevis terrastegels 50x50", "mooi terras", False),
    ("stenen", "Mbi betonsteen met kartelrand, 30 m2", False),
    ("stenen", "ongeveer 30 m2, zelf ophalen", True),
    ("gratis", "Gratis afhalen grindtegels 50/50 en 40/60", False),
    ("Gratis af te halen", "", True),
    ("Gebruikte klinkerkar / stenenwagen", "", False),
    ("Kunststof rijplaten / schotten", "verharding op straat of in de tuin", False),
    ("Betonnen klinkers / straatstenen", "gebruikt", False),
    ("Klinkers en betontegels 30x30", "gratis", False),      # alle vijf zulke partijen wees Margo af
    ("Waaltjes en betontegels", "", True),
    ("Circa 20 meter opsluitband", "Tevens waaltjes bij mijn andere advertenties", False),
    ("Klinkers cobbelstones 35 m2 GRATIS OPHALEN", "", False),
    ("Klinkers te koop", "H klinkers van morssinkhof infra", False),
    ("Gebakken klinkers en twee trommelstenen", "", True),
    ("Gratis mooie rode klinkers, 242 stuks.", "oprit", False),
    ("Oude klinkers", "2.500 stuks", True),
    ("Oude gebakken klinkers. 7 tot 8 mtr.", "", False),
    ("Klinkers 55 meter", "gratis", True),
    ("17 betonnen tegels en oude gebakken klinkers", "17 stuks tegels", True),
    ("Bakstenen waalformaat 20x10x5 cm - klinkers", "ideaal als klinkers voor terras of oprit, 34M2", True),
    ("Gebakken klinkers, rijntjes, rijnformaat", "staan in big bags", True),
    ("Graniet Kasseien + Beton Straatklinkers", "", True)])
def test_echte_advertenties_zonder_ai(titel, tekst, melden):
    uitkomst = kw.beoordeel(adv(titel, tekst), CFG, nieuwe_status(), None, {})
    assert uitkomst[0] == melden, uitkomst[1]


@pytest.mark.parametrize("aan", [False, True])
def test_sleutel_alleen_zet_ai_niet_aan(monkeypatch, aan):
    gebruikt = []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("LOOP_MINUTEN", "0")
    monkeypatch.setenv("DROOGTEST", "1")
    monkeypatch.setattr(kw, "laad_json", lambda pad, std: {**CFG, "ai_bij_gewone_meldingen": aan} if pad == kw.CONFIG_PAD else nieuwe_status())
    monkeypatch.setattr(kw, "bewaar_json", lambda *a: None)
    monkeypatch.setattr(kw, "start_ai", lambda: "AI")
    for naam in ("tenderned_controle", "bekendmakingen_controle"):
        monkeypatch.setattr(kw, naam, lambda *a: None)
    monkeypatch.setattr(kw, "controle", lambda cfg, status, droog, ronde, ai, opslag: gebruikt.append(ai) or 0)
    kw.main()
    assert gebruikt == (["AI"] if aan else [None])
    assert CFG["ai_bij_gewone_meldingen"] is False


def test_hapering_bij_telegram_wordt_opnieuw_geprobeerd(monkeypatch, tmp_path):
    klok = [1000.0]
    monkeypatch.setattr(kw.time, "time", lambda: klok[0])
    monkeypatch.setattr(kw.time, "sleep", lambda s: klok.__setitem__(0, klok[0] + s))
    monkeypatch.setattr(kw, "FEEDBACK_PAD", str(tmp_path / "f.enc"))
    monkeypatch.setenv("TELEGRAM_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-5")
    opslag = {"m1": {"gemeld": 1, "titel": "Waaltjes", "reacties": {}}}
    pogingen = []

    def telegram(methode, **v):
        if methode == "getUpdates":
            pogingen.append(klok[0])
            klok[0] += 1
            if len(pogingen) == 1:
                raise kw.urllib.error.URLError("weg")
            if len(pogingen) == 2:
                return [{"update_id": 7, "callback_query": {"id": "c", "data": "i|m1", "from": {"id": 3, "first_name": "Robin"},
                                                            "message": {"message_id": 1, "chat": {"id": -5}}}}]
            klok[0] += 45
            return []
        if methode == "editMessageReplyMarkup":
            raise kw.urllib.error.HTTPError("", 400, "message is not modified", {}, None)

    monkeypatch.setattr(kw, "telegram", telegram)
    status = {}
    kw.verwerk_reacties(status, opslag, 120)
    assert pogingen[1] - pogingen[0] <= 6
    assert opslag["m1"]["reacties"]["3"]["oordeel"] == "interessant" and status["telegram_offset"] == 8


@pytest.mark.parametrize("titel,tekst,melden", [("Gebakken klinkers", "ca. 20 m2", True), ("Gebakken klinkers", "19 m2", False),
                                                ("Gebakken klinkers", "", True), ("Waaltjes", "8 m2 rood en 15 m2 bruin, samen 23 m2", True)])
def test_ondergrens_20_m2_alleen_bij_vermelde_oppervlakte(titel, tekst, melden):
    assert kw.beoordeel(adv(titel, tekst), CFG, nieuwe_status(), None, {})[0] == melden


@pytest.fixture(autouse=True)
def geen_internet(monkeypatch):
    def dicht(url):
        raise OSError("geen internet in de test")
    monkeypatch.setattr(kw, "haal_bytes", dicht)


def test_hele_tekst_telt_mee(monkeypatch):
    begin = "Partij klinkers aangeboden vanwege het opnieuw aanleggen van de tuin en de oprit, alles netjes gestapeld. " * 2
    for rest, melden in (("Het zijn betonklinkers.", False), ("In totaal 9 m2.", False), ("In totaal 60 m2 gebakken.", True)):
        pagina = (f'<meta content="{begin[:200]}"/><div class="x"><div data-collapsable="description">{begin}<br />'
                  f"<br />{rest}</div></div>")
        monkeypatch.setattr(kw, "haal_bytes", lambda url, p=pagina: p.encode())
        monkeypatch.setattr(kw.time, "sleep", lambda s: None)
        a = adv("Klinkers", begin.strip())
        assert kw.beoordeel(a, CFG, nieuwe_status(), None, {})[0] == melden
    monkeypatch.setattr(kw, "haal_bytes", lambda url: 1 / 0)
    assert kw.beoordeel(adv("Klinkers", begin), CFG, nieuwe_status(), None, {})[0]      # storing: gewoon melden


@pytest.mark.parametrize("pad,titel,tekst,melden", [
    ("fietsen-en-brommers/scooters", "Gilera runner 50cc", "gevallen op natte klinkers", False),
    ("boeken/schoolboeken", "Klinkers - schrijfmethode", "", False),
    ("tuin-en-terras/grind-keien-en-split", "Grote kasseien", "", True),
    ("doe-het-zelf-en-verbouw/metselstenen", "Partij oude straatstenen", "", True)])
def test_buiten_de_categorie(pad, titel, tekst, melden):
    assert kw.beoordeel(adv(titel, tekst, pad), CFG, nieuwe_status(), None, {})[0] == melden


def test_onbekend_materiaal_komt_stil_binnen(monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-5")
    monkeypatch.setattr(kw.time, "sleep", lambda s: None)
    verstuurd = []
    monkeypatch.setattr(kw, "telegram", lambda methode, **v: verstuurd.append((v["disable_notification"], "Materiaal niet vermeld" in v["text"])))
    site = {"naam": "Marktplaats", "basis": "", "prefix": "", "zoekopdrachten": [None]}
    monkeypatch.setattr(kw, "haal_advertenties", lambda *a: ({"m1": adv("Gratis klinkers", nr="m1"), "m2": adv("Oude waaltjes", nr="m2")}, 0))
    kw.controle_site(CFG, site, {**nieuwe_status(), "sites_geleerd": ["Marktplaats|categorie"]}, False)
    assert sorted(verstuurd, reverse=True) == [(True, True), (False, False)]


@pytest.mark.parametrize("titel, door", [("Big bag kinker koppen", True), ("Kinder koppen gratis", True), ("Kinkerkopjes", True),
                                         ("Kinder koptelefoon", False), ("Kinder kopjes servies", False)])
def test_verkeerd_gespelde_kinderkoppen(titel, door):
    a = adv(titel, "Gratis op te halen")
    assert kw.beoordeel(a, CFG, nieuwe_status(), None, {})[0] is door
