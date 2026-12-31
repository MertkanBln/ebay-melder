"""Bildersuche: findet Angebote zu den Produkten aus produkte.txt über das Foto bei eBay.

eBay liefert dazu die 100 ähnlichsten Fotos. Der Titel entscheidet danach:
  "sicher"   Foto und Titel passen ungefähr (Knockout Kollection)  -> Push und normale Liste
  "aehnlich" nur das Foto passt                                    -> steht nur unter "Ähnliche Fotos"
"""
import base64
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

import tippfehler as tipp
from gemeinsam import SETS, wortform

ADRESSE = "https://api.ebay.com/buy/browse/v1/item_summary/search_by_image?"
ABSTAND = 14 * 60     # so oft sucht der Melder höchstens
JE_STUNDE = 145       # eBay-Abfragen, die Wächter und Melder je Stunde brauchen
NEU = 3 * 86400       # ältere Angebote stehen nur in der Liste, dafür klingelt nichts mehr
ZEIGEN = 12           # so viele ähnliche Fotos je Produkt
RANG = 40             # weiter hinten sieht nichts mehr ähnlich aus
EGAL = {"pokemon", "pokémon"}
GLEICH = {"kollektion": "kollektion collection kollection sammlung box set", "tin": "tin tins tinbox dose blechdose pokebox"}
GLEICH["collection"] = GLEICH["kollektion"]
GLEICH["tinbox"] = GLEICH["tin"]
# Andere Artikel, die auf Fotos fast gleich aussehen
FREMD = re.compile(r"\bmini[ -]?tins?\b|\bdeckbox|\bordner\b|\bbinder\b|\bsleeves?\b|\bplüsch|\bfigur(en)?\b|\bjumbo\b|\bposter\b"
                   r"|\bnur (karte|promo)|\bnm\b|\bkeine (booster|karten)|\bhüllen?\b|\bpin\b", re.I)


def reicht(uebrig, jetzt=None):
    """Bleibt bis zur neuen Zählung (gegen 9 Uhr) genug für den Wächter übrig?"""
    jetzt = jetzt or datetime.now(ZoneInfo("Europe/Berlin"))
    stunden = (9 - jetzt.hour - jetzt.minute / 60) % 24
    return uebrig is None or uebrig >= 100 + stunden * JE_STUNDE


def ist_neu(a):
    """Ein anderes Vorlage-Foto bringt auch uralte Angebote nach oben, die sollen nicht klingeln"""
    try:
        zeit = datetime.fromisoformat(a["itemCreationDate"].replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return True
    return time.time() - zeit.timestamp() < NEU


def an(datei="bildersuche.txt"):
    try:
        with open(datei, encoding="utf-8-sig") as f:
            zeilen = [z.strip().lower() for z in f if z.strip() and not z.startswith("#")]
    except (OSError, UnicodeDecodeError):
        return False
    return "an" in zeilen


def gruppen(begriff):
    """'(Pokemon,Pokémon) Knock Out' -> [['pokemon', …], ['knock'], ['out']]"""
    teile = re.findall(r"\([^)]*\)|\S+", begriff)
    return [[w.strip().lower() for w in t.strip("()").split(",") if w.strip()] for t in teile if not t.startswith("-")]


def _nah(wort, ziel):
    """Gleich oder nur vertippt. Kurze Wörter müssen genau stimmen."""
    if wort == ziel:
        return True
    grenze = 0 if len(ziel) < 5 else 1 if len(ziel) < 8 else 2
    # ein anderes richtiges Wort ist kein Tippfehler
    return bool(grenze) and wort not in tipp.WORTE and tipp.abstand(wort, ziel, grenze) <= grenze


def genau(titel, begriff):
    """Findet eBay das schon über den Text? Dann ist der Wächter zuständig."""
    t = wortform(titel)
    return all(any(f" {wortform(w).strip()} " in t for w in g) for g in gruppen(begriff))


def passt(titel, begriff):
    """Berichtigter Titel, wenn alle wichtigen Wörter ungefähr im Titel stehen, sonst None"""
    worte = wortform(titel).split()
    # "Knockout" und "Knock Out" sind dasselbe, auch vertippt
    paare = [a + b for a, b in zip(worte, worte[1:])]
    ziele = [g for g in gruppen(begriff) if not set(g) & EGAL]
    if not ziele:
        return None
    ersetzt, i = {}, 0
    while i < len(ziele):
        g = ziele[i]
        if i + 1 < len(ziele):  # zwei Suchwörter, die im Titel zusammengeschrieben sind
            zusammen = [(w, f"{a} {b}") for a in g for b in ziele[i + 1] for w in worte if len(a + b) >= 6 and _nah(w, a + b)]
            if zusammen:
                ersetzt[zusammen[0][0]] = zusammen[0][1]
                i += 2
                continue
        weit = {x for w in g for x in GLEICH.get(w, w).split()}
        fund = next((w for w in worte if w in weit), None)
        if fund in ("kollection", "sammlung"):
            ersetzt[fund] = "kollektion"
        elif fund in ("dose", "blechdose", "pokebox"):
            ersetzt[fund] = "tin"
        if not fund:
            fund = next(((w, z) for z in g for w in worte + paare if _nah(w, z)), None)
            if not fund:
                return None
            ersetzt[fund[0]] = fund[1]
        i += 1
    neu = " ".join(ersetzt.get(w, w) for w in worte)
    return neu


def fremd(titel, begriff, namen=""):
    """Der Titel nennt eindeutig etwas anderes: ein Set oder Pokémon, das nicht zum Produkt gehört"""
    if FREMD.search(titel):
        return True
    eigene = set(wortform(begriff.replace(",", " ") + " " + namen).split())
    t = wortform(titel)
    for paar in SETS.items():
        for satz in paar:
            if f" {satz} " in t and not set(satz.split()) <= eigene and satz not in (
                    "schwert schild", "sword shield", "karmesin purpur", "scarlet violet"):
                return True
    return bool({w for w in t.split() if w in NAMEN} - eigene)


def _namen():
    try:
        with open("pokemon_namen.json", encoding="utf-8") as f:
            return {w.lower() for paar in json.load(f).items() for w in paar if w.isalpha() and len(w) >= 4}
    except (OSError, ValueError):
        return set()


NAMEN = _namen()


def vorlage(treffer, unpassend, nr=0):
    """Foto eines gut passenden Angebots, reihum ein anderes, damit mehr Ansichten abgedeckt sind"""
    fotos = [a["image"]["imageUrl"] for a in treffer
             if (a.get("image") or {}).get("imageUrl", "").startswith("https://i.ebayimg.com/")
             and not unpassend(a["title"]) and not FREMD.search(a["title"])][:6]
    return fotos[nr % len(fotos)] if fotos else ""


def suche(foto, kopf):
    """Die 100 ähnlichsten Angebote, das ähnlichste zuerst"""
    with urllib.request.urlopen(urllib.request.Request(foto, headers={"User-Agent": "DealBaer/1.0"}), timeout=30) as f:
        bild = f.read(4_000_000)
    daten = json.dumps({"image": base64.b64encode(bild).decode()}).encode()
    werte = urllib.parse.urlencode({"limit": 100, "filter": "buyingOptions:{FIXED_PRICE|AUCTION}"})
    anfrage = urllib.request.Request(ADRESSE + werte, data=daten, headers={**kopf, "Content-Type": "application/json"})
    with urllib.request.urlopen(anfrage, timeout=40) as f:
        return json.load(f).get("itemSummaries", [])


def sortiere(treffer, begriffe, unpassend, bekannt=(), namen=""):
    """(sichere, ähnliche) Angebote. begriffe: alle Suchen, die zum selben Produkt gehören"""
    sicher, aehnlich = [], []
    for rang, a in enumerate(treffer):
        titel = a["title"]
        if a["itemId"] in bekannt or unpassend(titel) or any(genau(titel, b) for b in begriffe):
            continue
        neu = next((n for n in (passt(titel, b) for b in begriffe) if n), None)
        if neu and not FREMD.search(titel):
            sicher.append({**a, "_bild": 1, "_richtig": neu})
        elif rang < RANG and len(aehnlich) < ZEIGEN and not fremd(titel, " ".join(begriffe), namen):
            aehnlich.append({**a, "_bild": 1})
    return sicher, aehnlich
