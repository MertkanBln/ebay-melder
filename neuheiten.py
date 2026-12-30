"""Neue Sets und Vorbestellungen: liest sets.txt und vorbestellen.txt.

Beide Dateien schreibt eine tägliche Aufgabe. Was nicht genau ins Format passt oder zu einem
unbekannten Shop führt, wird übersprungen. Prüfen vor dem Speichern: python3 neuheiten.py
"""
import re
import sys
from datetime import date
from urllib.parse import urlsplit

from gemeinsam import neue_sets, wortform

PRODUKTE = {"d36": "36er Display", "d18": "18er Display", "ttb": "Top-Trainer-Box", "bundle": "Boosterbundle",
            "center": "Pokémon-Center-Box", "upc": "Ultra-Premium-Kollektion", "koll": "Kollektion",
            "tin": "Tin-Box", "mini": "Mini-Tin", "blister": "Blister", "booster": "Booster"}
IMMER = ("d36", "ttb", "bundle")  # gibt es zu jedem Set, auch wenn noch kein Shop bekannt ist
# Nur diese Shops dürfen auf die Seite, damit nie ein Fake-Shop verlinkt wird
SHOPS = """amazon.de pokemoncenter.com mediamarkt.de saturn.de thalia.de smythstoys.com mueller.de otto.de
galeria.de ebay.de cardmarket.com mydealz.de tcgviert.com gate-to-the-games.de comicplanet.de fantasiacards.de
card-corner.de trader-online.de shophotep.com""".split()
FRISCH = 3    # so viele Tage gilt "vorbestellbar" als sicher
HOECHSTENS = 21  # ältere Funde verschwinden


def erlaubt(link):
    teile = urlsplit(link)
    wirt = (teile.hostname or "").removeprefix("www.")
    return teile.scheme == "https" and not teile.username and any(wirt == s or wirt.endswith("." + s) for s in SHOPS)


def lade_vorbestellungen(heute=None, datei="vorbestellen.txt"):
    """([Eintrag, …], Stand, [Fehler, …])"""
    heute = heute or date.today()
    liste, stand, fehler, schon = [], "", [], set()
    namen = {wortform(s["de"]): s["de"] for s in neue_sets()}
    try:
        with open(datei, encoding="utf-8-sig") as f:
            zeilen = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return [], "", ["vorbestellen.txt fehlt"]
    for nr, zeile in enumerate(zeilen, 1):
        if zeile.startswith("#"):
            fund = re.match(r"# Stand: (\d{4}-\d\d-\d\d)\s*$", zeile)
            stand = fund[1] if fund else stand
            continue
        if not zeile.strip():
            continue
        teile = [t.strip() for t in zeile.split("|")]
        try:
            if len(teile) not in (7, 8):
                raise ValueError("braucht 7 oder 8 Teile")
            satz, art, shop, preis, status, tag, link = teile[:7]
            if wortform(satz) not in namen:
                raise ValueError("Set steht nicht in sets.txt")
            if art not in PRODUKTE or status not in ("ja", "bald", "aus") or not 0 < len(shop) <= 30:
                raise ValueError("Produkt, Status oder Shop stimmt nicht")
            if not re.fullmatch(r"\d{1,4}(\.\d{1,2})?|", preis) or status == "ja" and not preis:
                raise ValueError("Preis stimmt nicht")
            if not erlaubt(link):
                raise ValueError("Shop ist nicht freigegeben")
            alter = (heute - date.fromisoformat(tag)).days
            if alter < -1:
                raise ValueError("Tag liegt in der Zukunft")
            if (wortform(satz), art, shop.lower()) in schon:
                raise ValueError("doppelt")
        except ValueError as grund:
            fehler.append(f"Zeile {nr}: {grund}")
            continue
        schon.add((wortform(satz), art, shop.lower()))
        if alter <= HOECHSTENS:
            liste.append({"set": namen[wortform(satz)], "k": art, "s": shop, "st": status, "d": tag, "u": link,
                          "p": round(float(preis) * 100) if preis else 0, "z": (teile[7] if len(teile) > 7 else "")[:60],
                          "alt": int(alter > FRISCH)})
    return liste, stand, fehler


def uvp(art):
    import produktinfo
    return produktinfo.UVP.get(PRODUKTE[art], 0)


def kommende(heute=None):
    """Angekündigte Sets, die noch nicht erschienen sind"""
    heute = (heute or date.today()).isoformat()
    return sorted((s for s in neue_sets() if s["tag"] >= heute[:len(s["tag"])]), key=lambda s: s["tag"])


def cardmarket(preise, fotos):
    """{(Set englisch, Art): (Nummer, Trend, Bild)}"""
    import katalog
    import produktinfo
    from bilder import kennung
    ergebnis = {}
    arten = katalog.einteilen(preise["p"]) if preise else {}
    for p in (preise or {"p": []})["p"]:
        k = arten.get(p[0])
        if k not in katalog.MIT_SET or re.search("Enhanced|Sleeved|Plus", p[1]):
            continue
        satz, variante = produktinfo.zerlege(re.sub(r"[()\[\]:]", " ", katalog.set_teil(p[1], k)))
        if not variante:
            ergebnis.setdefault((satz, k), (p[0], p[2], kennung(fotos.get(p[0]))))
    return ergebnis


def baue(preise, fotos, heute=None):
    """Daten für Markt → Neuheiten → Vorbestellen"""
    liste, stand, fehler = lade_vorbestellungen(heute)
    for f in fehler:
        print("Vorbestellen übersprungen,", f)
    preis, sets = cardmarket(preise, fotos), []
    rang = {"ja": 0, "bald": 1, "aus": 2}
    for s in kommende(heute):
        produkte = []
        for k, name in PRODUKTE.items():
            shops = [{x: e[x] for x in ("s", "p", "st", "d", "u", "z", "alt")} for e in liste
                     if e["set"] == s["de"] and e["k"] == k]
            cm = preis.get((wortform(s["en"]).strip(), k))
            if not shops and k not in IMMER:
                continue
            shops.sort(key=lambda e: (rang[e["st"]], e["p"] or 1e9))
            produkte.append({"k": k, "a": name, "uvp": uvp(k), "l": shops,
                             **({"nr": cm[0], "c": cm[1], "f": cm[2]} if cm else {})})
        sets.append({"n": s["de"], "t": s["tag"], "p": produkte})
    print("Neuheiten:", len(sets), "Sets,", len(liste), "Shop-Einträge")
    return {"stand": stand, "sets": sets}


def beste(vor):
    """Für die Startseite: je Produkt der günstigste Shop, bei dem man vorbestellen kann"""
    return [{"n": p["a"], "s": s["n"], "h": p["l"][0]["s"], "p": p["l"][0]["p"] / 100, "uvp": p["uvp"] / 100,
             "u": p["l"][0]["u"], "d": p["l"][0]["d"] if p["l"][0]["alt"] else ""}
            for s in vor["sets"] for p in s["p"] if p["l"] and p["l"][0]["st"] == "ja"]


def geld(cent):
    return f"{cent / 100:.2f}".replace(".", ",") + " €"


def meldungen(bekannt, heute=None):
    """([(Titel, Text), …], neue Merkliste). bekannt=None: beim ersten Mal nur merken"""
    liste, _, _ = lade_vorbestellungen(heute)
    nachrichten, merken = [], set(bekannt or [])
    for s in kommende(heute):
        schluessel = "set|" + s["en"].lower()
        if schluessel not in merken:
            merken.add(schluessel)
            wann = date.fromisoformat(s["tag"]).strftime("am %d.%m.%Y") if len(s["tag"]) == 10 else \
                "voraussichtlich " + s["tag"][5:] + "/" + s["tag"][:4]
            nachrichten.append(("🆕 Neues Set angekündigt", f"{s['de']}\nErscheint {wann}"))
    gruppen = {}
    for e in liste:
        gruppen.setdefault((e["set"], e["k"]), []).append(e)
    offen = {s["de"] for s in kommende(heute)}
    neu = {}
    for (satz, k), shops in gruppen.items():
        frei = sorted((e for e in shops if e["st"] == "ja"), key=lambda e: e["p"])
        stufen = [f"vor|{satz}|{k}", f"uvp|{satz}|{k}"]
        if frei and all(e["alt"] for e in frei):
            continue  # alter Fund, vermutlich schon weg: erst melden, wenn er bestätigt ist
        frei = [e for e in frei if not e["alt"]]
        if not frei or satz not in offen:
            merken -= set(stufen)  # wieder ausverkauft: beim nächsten Mal nochmal melden
            continue
        e, grenze = frei[0], uvp(k)
        jetzt = stufen if grenze and e["p"] <= grenze else stufen[:1]
        if set(jetzt) - merken:
            merken |= set(jetzt)
            unter = grenze - e["p"]
            wort = "" if not grenze else " · genau UVP" if not unter else \
                f" · {geld(abs(unter))} {'unter' if unter > 0 else 'über'} UVP"
            neu.setdefault(satz, []).append(f"{PRODUKTE[k]}: {geld(e['p'])} bei {e['s']}{wort}")
    nachrichten += [(f"📦 Vorbestellen: {satz}", "\n".join(zeilen)) for satz, zeilen in neu.items()]
    return ([] if bekannt is None else nachrichten), sorted(merken)


if __name__ == "__main__":
    _, tag, probleme = lade_vorbestellungen()
    probleme += neue_sets(pruefen=True)
    if not tag:
        probleme.append("Die Zeile '# Stand: JJJJ-MM-TT' fehlt")
    print("\n".join(probleme) if probleme else "Alles in Ordnung")
    sys.exit(bool(probleme))
