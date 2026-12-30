"""Produktbilder: Welche Bildnummer gehört zu welchem Cardmarket-Produkt?

bilder.json: {Cardmarket-Nummer: [Bildnummer, offizielle deutsche Produktseite, 1 = Bild vom 36er]}
Zuordnung: pkmjson (github.com/ArthurG-data/pkmjson, CC BY 4.0). Die Bilder selbst liegen bei
TCGplayer und werden nur verlinkt, nie kopiert. Neue Sets kommen einmal am Tag über
tcgcsv.com dazu.
"""
import json
import os
import re
import shutil
import time
import unicodedata
from datetime import datetime, timedelta, timezone

WEG = set("pokemon tcg the of and a with version international eu line".split())
EIN = {"tins": "tin", "boxes": "box", "blisters": "blister", "collectors": "collector",
       "chests": "chest", "ultrapremium": "ultra"}
ANDERS = re.compile(r"Exclusive|\bCase\b|US Version|Retail|Set of|Display|Code Card|Art Bundle")
LISTE = "https://tcgcsv.com/tcgplayer/3/"
KOPF = {"User-Agent": "DealBaer/1.0 (github.com/MertkanBln/ebay-melder)"}


def worte(name):
    """'Surging Sparks Booster Pack' und 'Surging Sparks Booster' ergeben dasselbe"""
    t = unicodedata.normalize("NFD", name.lower())
    t = "".join(z for z in t if not unicodedata.combining(z))
    t = re.sub(r"['’]", "", t)
    t = t.replace("three pack", "3pack").replace("single pack", "1pack")
    t = re.sub(r"\b(\d)[- ]pack\b", r"\1pack", t)
    t = re.sub(r"booster pack\b", "booster", t)
    t = re.sub(r"\(lgs\)|\bexclusive\b", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return frozenset(EIN.get(w, w) for w in t.split() if w not in WEG)


def finde(name, kat, liste):
    """liste: [(Name, Wörter, Bildnummer)]. Nur ein eindeutiger Treffer zählt."""
    ziel = worte(name)
    funde = [x for x in liste if x[1] == ziel]
    if len({x[2] for x in funde}) > 1:
        funde = [x for x in funde if not ANDERS.search(x[0])]
    if not funde and kat == "mini":  # 'Bulbasaur Mini Tin' gegen 'Mini Tin [Bulbasaur & Pidgey]'
        funde = [x for x in liste if "mini" in x[1] and ziel < x[1] and len(x[1] - ziel) <= 2
                 and not ANDERS.search(x[0])]
    nummern = {x[2] for x in funde}
    return nummern.pop() if len(nummern) == 1 else None


LETZTE = {}  # Ergebnis des letzten Laufs, auch für den Bereich Günstig


def kennung(eintrag):
    """Kurzform für Listen: 123 = englisches Bild 123, "d123" = eigenes deutsches Bild,
    "b456" = deutsches Bild des Boosters mit der Cardmarket-Nummer 456"""
    if not eintrag:
        return 0
    if len(eintrag) > 4:
        return f"b{eintrag[4]}"
    return f"d{eintrag[0] or ''}" if len(eintrag) > 3 else eintrag[0]


def deutsche(bilder, ordner="produktbilder"):
    """Offizielle deutsche Pressebilder: produktbilder/<Cardmarket-Nummer>.webp"""
    if not os.path.isdir(ordner):
        return
    shutil.copytree(ordner, "_site/" + ordner, dirs_exist_ok=True)
    for datei in os.listdir(ordner):
        n = datei.removesuffix(".webp")
        if n.isdigit():
            alt = bilder.get(int(n)) or [0]
            bilder[int(n)] = [0 if len(alt) > 2 else alt[0], alt[1] if len(alt) > 1 else "", 0, 1]


def booster_bilder(bilder, preise, arten):
    """Displays und Bundles ohne deutsches Bild zeigen den deutschen Booster, der drin ist"""
    from katalog import set_teil
    satz = {p[0]: set_teil(p[1], arten[p[0]]).strip().lower() for p in preise["p"]
            if arten.get(p[0]) in ("booster", "d36", "d18", "bundle")}
    booster = {satz[n]: n for n, k in arten.items() if k == "booster" and len(bilder.get(n) or []) > 3}
    for n, k in arten.items():
        if k in ("d36", "d18", "bundle") and len(bilder.get(n) or []) < 4 and satz.get(n) in booster:
            alt = bilder.get(n) or [0]
            bilder[n] = [alt[0], alt[1] if len(alt) > 1 else "", alt[2] if len(alt) > 2 else 0, 0, booster[satz[n]]]


def lade(preise, arten, abruf, seite, pause=0.3):
    """Feste Zuordnung aus bilder.json, dazu die Bilder ganz neuer Sets"""
    with open("bilder.json", encoding="utf-8") as f:
        bilder = {int(n): w for n, w in json.load(f).items()}
    try:
        neu = abruf(f"{seite}bilder_neu.json?t={int(time.time())}")
        assert isinstance(neu["b"], dict)
    except Exception:
        neu = {"zeit": 0, "b": {}}
    if time.time() - neu["zeit"] > 22 * 3600:  # höchstens einmal am Tag nachsehen
        try:
            neu = {"zeit": int(time.time()), "b": {**neu["b"], **suche(preise, arten, bilder, abruf, pause)}}
        except Exception as fehler:  # nächster Versuch erst in ein paar Stunden
            print("Neue Bilder übersprungen:", repr(fehler)[:120])
            neu["zeit"] = int(time.time()) - 18 * 3600
    with open("_site/bilder_neu.json", "w", encoding="utf-8") as f:
        json.dump(neu, f, separators=(",", ":"))
    for n, b in neu["b"].items():
        bilder.setdefault(int(n), [b])
    # 18er Displays ohne eigenes Foto zeigen den 36er desselben Sets, das steht dann dabei
    namen = {p[0]: p[1] for p in preise["p"]}
    gross = {namen[n]: n for n, k in arten.items() if k == "d36"}
    for n, k in arten.items():
        g = gross.get(namen[n].replace(" (18 Boosters)", ""))
        if k == "d18" and n not in bilder and g in bilder:
            bilder[n] = [bilder[g][0], "", 1]
    deutsche(bilder)
    booster_bilder(bilder, preise, arten)
    LETZTE.clear()
    LETZTE.update(bilder)
    print("Deutsche Bilder:", sum(len(b) > 3 and b[3] for b in bilder.values()),
          "dazu mit deutschem Booster:", sum(len(b) > 4 for b in bilder.values()))
    print("Produktbilder:", sum(n in bilder for n in arten), "von", len(arten))
    return bilder


def suche(preise, arten, bilder, abruf, pause):
    fehlt = [p for p in preise["p"] if p[0] in arten and p[0] not in bilder and p[0] > 860000]
    if not fehlt:
        return {}
    grenze = (datetime.now(timezone.utc) - timedelta(days=240)).isoformat()[:10]
    gruppen = [g for g in abruf(LISTE + "groups", kopf=KOPF)["results"]
               if g.get("publishedOn", "")[:10] >= grenze
               or re.search(r"Miscellaneous|Promo", g.get("name", ""))]
    liste = []
    for g in gruppen[:25]:
        time.sleep(pause)
        for x in abruf(f"{LISTE}{g['groupId']}/products", kopf=KOPF)["results"]:
            if not x.get("extendedData") or not any(e.get("name") == "Number" for e in x["extendedData"]):
                if x.get("imageCount", 1):
                    liste.append((x["name"], worte(x["name"]), x["productId"]))
    funde = {str(p[0]): finde(p[1], arten[p[0]], liste) for p in fehlt}
    funde = {n: b for n, b in funde.items() if b}
    print("Neue Bilder:", len(funde), "von", len(fehlt), "aus", len(gruppen), "Listen")
    return funde
