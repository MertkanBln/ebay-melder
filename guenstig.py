"""Reiter Markt, Günstig: der günstigste deutsche Sofort-Kauf bei eBay je Produktart.

Wie beim Amazon-Vergleich gilt: lieber kein Preis als ein falscher.
"""
import json
import re
import time
from datetime import date

import bilder
import katalog
import produktinfo
from gemeinsam import AMAZON, SETS, neue_sets, wortform
from vergleich import (MEHRERE, RAUS, arten_in, brauchbar, gesamt, hat, ist_deutsch,
                       lies_artikel)

AB = "2023-06"  # Sets, die noch als aktuell gelten
SPRACHE = "(deutsch,german,DE)"
# Suchwort je Set, so wie es in deutschen Titeln steht
SUCHWORT = {
    "paldea evolved": "Paldea", "obsidian flames": "Obsidianflammen", "151": "151",
    "paradox rift": "Paradoxrift", "paldean fates": "Schicksale", "temporal forces": "Gewalten",
    "twilight masquerade": "Zwielicht", "shrouded fable": "Sagen", "stellar crown": "Stellarkrone",
    "surging sparks": "Funken", "prismatic evolutions": "Prismatische",
    "journey together": "Reisegefährten", "destined rivals": "Rivalen", "black bolt": "Blitze",
    "white flare": "Flammen", "mega evolution": "Mega", "phantasmal flames": "Fatale",
    "ascended heroes": "Erhabene", "perfect order": "Ordnung", "chaos rising": "Chaos",
    "pitch black": "Dunkelnacht", "30th celebration": "Jahre", "delta reign": "Herrschaft",
}
MUSTER = {"30th celebration": "30 jahre|30 jahr|30 jähriges|30th|30 jubiläum|30 celebration",
          "obsidian flames": "obsidianflammen|obsidian flammen|obsidian flames",
          "151": "151", "mega evolution": "mega entwicklung|mega evolution",
          "surging sparks": "stürmische funken|stuermische funken|surging sparks",
          "journey together": "reisegefährten|reisegefaehrten|journey together",
          "white flare": "weiße flammen|weisse flammen|white flare"}
for _s in neue_sets():
    SUCHWORT.setdefault(wortform(_s["en"]).strip(), _s["wort"])
# noch nicht erschienene Sets: "Mega-Entwicklung Flinke Fäuste" ist nicht das Set Mega-Entwicklung
KOMMT = "|".join([wortform(_s[k]).strip() for _s in neue_sets() for k in ("de", "en")] or ["flinke fäuste"])
ANDERE = "|".join(  # ältere Sets und Reihen, die hier nicht mitmachen
    sorted({w for d, e in SETS.items() for w in (d, e)
            if produktinfo.ERSCHIENEN.get(e, "") < AB and e not in ("scarlet violet",)}, key=len, reverse=True))
# Produktart: (Suchwörter, Mindestpreis, Anzahl Booster)
ARTEN = {
    "booster": ("(Booster,Boosterpack)", 3, 1), "bundle": ("(Bundle,Boosterbundle)", 15, 6),
    "ttb": ("(Trainer,ETB,TTB)", 27, 9), "display": ("Display", 45, 0),
}
REIHENFOLGE = ["booster", "bundle", "ttb", "d18", "d36", "blister", "mini", "tin", "koll", "upc"]
NUR_BOOSTER = re.compile(
    r" (artset|art set|artworks?set|\d+ (verschiedene |unterschiedliche )?artworks|set|jumbo|fun ?pack|"
    r"mini ?booster|karte|rare|full ?art|vollbild|gewogen|light|leicht|mcdonald\w*|box|boosterbox|bundle|gewinnspiel|"
    r"([2-9]|[1-9]\d) ?x?|x ([2-9]|\d\d)) ")
EINZELN = re.compile(r" (einzelne[rsn]?|einzelbooster|single|1x|1 x|1er|1 booster|10 karten|10 cards|"
                     r"(frisch )?aus (einem |dem )?(display|18er display|36er display)|"
                     r"1 (stück|stk)|kp ?\d+|sv ?\d+|me ?\d+|2023|2024|2025|2026) ")


def sets():
    """{Set: Suchmuster} für alle Sets, die schon erschienen und noch aktuell sind"""
    heute = date.today().isoformat()[:7]
    ergebnis = {}
    for satz in SUCHWORT:
        if AB <= produktinfo.ERSCHIENEN.get(satz, "9") <= heute:
            namen = [d for d, e in SETS.items() if e == satz] + [satz]
            ergebnis[satz] = MUSTER.get(satz) or "|".join(namen)
    return ergebnis


def erkenne(titel, SAETZE):
    """(Produktart, Set) oder None, wenn irgendetwas nicht eindeutig ist"""
    t = wortform(titel)
    if not ist_deutsch(titel) or re.search(r"\d{1,3} ?/ ?\d{2,3}", titel) or re.search(f" ({ANDERE}) ", t):
        return None
    funde = [s for s, m in SAETZE.items() if hat(m, t)]
    if len(funde) > 1 and "mega evolution" in funde:  # steht bei allen neuen Sets davor
        funde.remove("mega evolution")
    if len(funde) != 1:
        return None
    satz, arten = funde[0], arten_in(t)
    if satz == "mega evolution" and hat("mega [a-zäöü]+ ex|" + KOMMT, t):
        return None
    if not arten and hat(r"booster|boosterpacks?|boosterpackung|booster pack", t):
        ohne = t.replace(" 151 ", " ") if satz == "151" else t
        ohne = re.sub(r" (30 (jahre?|jähriges)|30th) ", " ", ohne)
        for _ in range(3):
            ohne = EINZELN.sub(" ", ohne)
        if NUR_BOOSTER.search(ohne) or RAUS.search(ohne):
            return None
        return "booster", satz
    if arten == {"display"} and "aus" in t.split():  # Booster aus einem Display
        ohne = EINZELN.sub(" ", t)
        if "display" not in arten_in(ohne) and hat("booster|boosterpack", ohne):
            return None if NUR_BOOSTER.search(ohne) or RAUS.search(ohne) else ("booster", satz)
    if RAUS.search(t) or MEHRERE.search(t) or hat("set (von )?[2-9]|[2-9] set", t):
        return None
    if arten == {"trainer"}:
        return "ttb", satz
    if arten == {"bundle"}:
        if hat(r"([2-5]|[7-9]|\d\d) ?x? (booster|boosterpacks?|packs?|bundles?)", t) or not hat(
                r"booster ?bundle|boosterbundle|bundle (mit )?6 booster|6 booster bundle", t):
            return None
        return "bundle", satz
    if arten == {"display"}:
        klein, gross = hat("18|18er|18x", t), hat("36|36er|36x", t)
        return None if klein == gross else ("d18" if klein else "d36", satz)
    return None


def nummern(preise, arten):
    """{(Art, Set): [(Produktnummer, Variante, Trend in Euro)]}"""
    ergebnis = {}
    for p in preise["p"]:
        k = arten.get(p[0])
        if k not in ("ttb", "bundle", "d18", "d36", "booster") or re.search("Enhanced|Sleeved|Plus", p[1]):
            continue
        satz, variante = produktinfo.zerlege(re.sub(r"[()\[\]:]", " ", katalog.set_teil(p[1], k)))
        ergebnis.setdefault((k, satz), []).append((p[0], variante, p[2] / 100))
    return ergebnis


def begriffe(SAETZE):
    """Wenige gebündelte Suchen, eBay erlaubt höchstens 100 Zeichen"""
    for art, (woerter, ab, _) in ARTEN.items():
        platz, paket = 100 - len(woerter) - len(SPRACHE) - 4, []
        for wort in dict.fromkeys(SUCHWORT[s] for s in SAETZE):
            if len(",".join(paket + [wort])) > platz:
                yield f"({','.join(paket)}) {woerter} {SPRACHE}", ab
                paket = []
            paket.append(wort)
        if paket:
            yield f"({','.join(paket)}) {woerter} {SPRACHE}" if len(paket) > 1 else \
                f"{paket[0]} {woerter} {SPRACHE}", ab


def kurz(a, summe):
    return {"g": summe[0], "v": summe[1], "u": a["itemWebUrl"], "l": a["itemLocation"]["country"],
            "f": (a.get("image") or {}).get("imageUrl", "")}


def neu_suchen(preise, arten, suche):
    SAETZE, ids = sets(), nummern(preise, arten)
    angebote, zahl = {}, 0
    for begriff, ab in begriffe(SAETZE):
        for seite in range(2):
            zahl += 1
            antwort = suche(begriff, ab, seite * 200)
            for a in antwort.get("itemSummaries") or []:
                angebote[a["itemId"]] = a
            if (seite + 1) * 200 >= antwort.get("total", 0):
                break
    beste = {}
    for a in angebote.values():
        summe = gesamt(a) if brauchbar(a) else None
        fund = erkenne(a["title"], SAETZE) if summe else None
        if not fund or fund not in ids:
            continue
        # richtige Variante, wenn sie im Titel steht, sonst irgendeine zum Preisvergleich
        t = wortform(a["title"])
        wahl = [x for x in ids[fund] if x[1] and any(
            f" {w} " in t for w in (x[1], wortform(produktinfo.VARIANTEN.get(x[1], x[1])).strip()))]
        nr, _, trend = (wahl or sorted(ids[fund], key=lambda x: x[2]))[0]
        if not 0.5 <= summe[0] / trend <= 3:  # vermutlich etwas anderes
            continue
        if fund not in beste or summe[0] < beste[fund]["g"]:
            beste[fund] = {**kurz(a, summe), "nr": nr, "k": fund[0], "n": produktinfo.deutsch(fund[1]),
                           "b": {"d18": 18, "d36": 36}.get(fund[0]) or ARTEN[fund[0]][2],
                           # w: Variante steht nicht im Titel, das Foto zeigt vielleicht eine andere
                           **({"w": 1} if len(ids[fund]) > 1 and not wahl else {})}
    print("Günstig:", zahl, "Abfragen,", len(angebote), "Angebote,", len(beste), "sichere Treffer")
    return sorted(beste.values(), key=lambda x: x["g"])


def aus_amazon(zeilen, treffer):
    """Tins, Blister und Kollektionen kommen aus dem Vergleich für die Amazon-Liste"""
    from vergleich import SETS as KUERZEL
    ergebnis = []
    for zeile in zeilen:
        x = lies_artikel(zeile)
        t = treffer.get(x["asin"])
        k = {frozenset({"tin"}): "tin", frozenset({"mini"}): "mini", frozenset({"blister"}): "blister",
             frozenset({"upc"}): "upc", frozenset({"super"}): "upc"}.get(frozenset(x["arten"]))
        if k is None and not x["arten"] - {"figur", "ordner", "poster", "sticker", "deck"}:
            k = "koll"
        if not t or not k or x["asin"] not in AMAZON:
            continue
        satz = KUERZEL.get(x["set"], "").split("|")[0].title() if x["set"] in KUERZEL else ""
        satz = {"30 Jahre": "30 Jahre", "Prismatische Entwicklung(En)?": "Prismatische Entwicklungen",
                "Delta Herrschaft": "Delta-Herrschaft"}.get(satz, satz)
        name = x["name"].replace("Tin-Box ", "").replace("Mini-Tin ", "").replace("Tin ", "")
        ergebnis.append({"g": t["g"], "v": t["v"], "u": t["u"], "l": t["l"], "f": t["b"],
                         "nr": AMAZON[x["asin"]], "k": k, "n": name, "s": satz, "b": x["blister"]})
    return sorted(ergebnis, key=lambda x: x["g"])


def baue(preise, abruf, seite, suche, minuten, zeilen, treffer, zeit):
    """Schreibt guenstig.json: {zeit, l: [...]}. Fehler halten die Webseite nie auf."""
    arten = katalog.einteilen(preise["p"])
    try:
        alt = abruf(f"{seite}guenstig.json?t={int(time.time())}")
        assert alt["f"] == 1
    except Exception:
        alt = {"zeit": 0, "sets": []}
    if time.time() - alt["zeit"] > minuten * 60 and suche:
        try:
            davor = {(x["k"], x["nr"]): (x["g"], x["u"]) for x in alt["sets"]}
            alt = {"zeit": int(time.time()), "sets": neu_suchen(preise, arten, suche)}
            jetzt = {(x["k"], x["nr"]): (x["g"], x["u"]) for x in alt["sets"]}
            print("Günstig: seit der letzten Suche geändert:",
                  sum(davor.get(k) != w for k, w in jetzt.items()), "von", len(jetzt))
        except Exception as fehler:
            print("Günstig, Suche übersprungen:", repr(fehler)[:120])
    if time.time() - alt["zeit"] > 5.5 * 3600:  # zu alt, dann lieber nichts zeigen
        alt["sets"] = []
    extra = aus_amazon(zeilen, treffer) if treffer else []
    for x in alt["sets"] + extra:  # Original-Produktbild, wenn es genau dieses Produkt zeigt
        b = bilder.LETZTE.get(x["nr"])
        x["o"] = bilder.kennung(b) if b and (len(b) > 4 or not (len(b) > 2 and b[2])) else 0
    print("eBay-Fotos statt englischem Bild möglich:",
          len({x["nr"] for x in alt["sets"] + extra if x["f"] and not x.get("w") and str(x["o"])[0] not in "db"}))
    daten = {"f": 1, "zeit": alt["zeit"], "sets": alt["sets"],
             "extra": extra, "jetzt": zeit or int(time.time()),
             "k": REIHENFOLGE}
    with open("_site/guenstig.json", "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, separators=(",", ":"))
    return daten
