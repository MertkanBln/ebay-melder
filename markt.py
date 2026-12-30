"""Reiter Markt: Preis-Trends von Cardmarket und Termine aus termine.txt"""
import json
import re
import time
from datetime import date, datetime, timedelta, timezone

import bilder
import katalog
import neuheiten
from produktinfo import deutsch, info

SPIEGEL = "https://raw.githubusercontent.com/ZyzyThePizi/pokemon-price-data/main/prices/"
ARTEN = [(" Booster Box (18 Boosters)", "18er Display"), (" Booster Box", "36er Display"),
         (" Elite Trainer Box", "Top-Trainer-Box"), (" Booster Bundle", "Boosterbundle")]
TAGE = 100  # so viele Tage bleiben gespeichert
SPANNEN = {7: 5, 14: 5, 30: 8, 90: 15}  # Tage: so oft muss sich der Preis bewegt haben


def auswahl(liste):
    """Displays, Top-Trainer-Boxen und Bundles der Sets, die es auch bei uns gibt"""
    def teil(name):
        return next(((name[:-len(e)], a) for e, a in ARTEN if name.endswith(e)), None)

    hier = {teil(p[1])[0] for p in liste
            if p[1].endswith((" Elite Trainer Box", " Booster Bundle"))}
    funde = {}
    for p in liste:
        t = teil(p[1])
        if t and t[0] in hier and "Center" not in t[0] and "Battle Deck" not in t[0]:
            funde[p[0]] = t
    return funde


def verlauf(preise, lade, abruf):
    """{Tag: {Produktnummer: Cent}} der letzten Wochen, fehlende Tage werden nachgeholt"""
    try:
        alt = lade()
    except Exception:
        alt = {}
    try:  # Verlauf seit September 2026, damit 30 und 90 Tage sofort gehen
        with open("verlauf_start.json", encoding="utf-8") as f:
            for t, w in json.load(f).items():
                alt[t] = {**w, **alt.get(t, {})}
    except (OSError, ValueError):
        pass
    if not preise:
        return alt
    heute = date.fromisoformat(preise["stand"])
    grenze = (heute - timedelta(days=TAGE)).isoformat()
    tage = {t: w for t, w in alt.items() if grenze <= t <= heute.isoformat()}
    ids = {**auswahl(preise["p"]), **katalog.einteilen(preise["p"])}
    tage[heute.isoformat()] = {str(p[0]): p[2] for p in preise["p"] if p[0] in ids}
    for zurueck in range(1, 15):
        tag = heute - timedelta(days=zurueck)
        if tag.isoformat() in tage:
            continue
        try:
            daten = abruf(f"{SPIEGEL}{tag:%Y/%m/%d}.json")
            tage[tag.isoformat()] = {str(w[0]): round(w[2] * 100) for w in daten["rows"]
                                     if w[0] in ids and w[2]}
        except Exception as fehler:  # Tag gibt es nicht mehr, dann fehlt er eben
            print("Trends, Tag fehlt:", tag, repr(fehler)[:80])
    return dict(sorted(tage.items()))


def vergleichstag(preise, tage, spanne):
    """Der gespeicherte Tag, der dem Anfang des Zeitraums am nächsten liegt"""
    ziel = date.fromisoformat(preise["stand"]) - timedelta(days=spanne)
    start = min(tage, key=lambda t: abs((date.fromisoformat(t) - ziel).days))
    # bei kurzen Zeiträumen höchstens zwei Tage daneben
    return start if abs((date.fromisoformat(start) - ziel).days) <= (2 if spanne < 30 else 5) else None


def trends(preise, tage, spanne):
    """Die größten Gewinner und Verlierer, nur Produkte, die regelmäßig verkauft werden"""
    ende = date.fromisoformat(preise["stand"])
    start = vergleichstag(preise, tage, spanne)
    if not start:
        return None
    zeit = [t for t in tage if start <= t <= ende.isoformat()]
    liste = []
    for nummer in auswahl(preise["p"]):
        kurve = [tage[t][str(nummer)] for t in zeit if str(nummer) in tage[t]]
        if (str(nummer) not in tage[start] or len(kurve) < len(zeit) * 0.8
                or not 2000 <= kurve[0] or kurve[-1] > 100000
                or len(set(kurve)) < SPANNEN[spanne]):
            continue
        prozent = round((kurve[-1] / kurve[0] - 1) * 100, 1)
        if abs(prozent) >= 1:
            liste.append([nummer, prozent])
    liste.sort(key=lambda x: x[1])
    return {"auf": [x for x in liste[::-1] if x[1] > 0][:10],
            "ab": [x for x in liste if x[1] < 0][:10], "von": start}


def produkte(preise, tage, listen, fotos):
    """Name, Kurve, UVP und Inhalt für alle Produkte, die in den Listen stehen"""
    noetig = {n for x in listen.values() if x for k in ("auf", "ab") for n, _ in x[k]}
    wahl, wert = auswahl(preise["p"]), {p[0]: p[2] for p in preise["p"]}
    return {n: {"n": deutsch(wahl[n][0]), "a": wahl[n][1], "c": wert[n],
                "k": [w.get(str(n)) for w in tage.values()],
                **({"f": fotos[n]} if n in fotos else {}), **info(*wahl[n])} for n in noetig}


def termine():
    """Liest termine.txt, kaputte Zeilen werden übersprungen"""
    liste, stand = [], ""
    try:
        with open("termine.txt", encoding="utf-8-sig") as f:
            zeilen = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return [], ""
    for zeile in zeilen:
        if zeile.startswith("#"):
            fund = re.match(r"# Stand: (\d{4}-\d\d-\d\d)", zeile)
            stand = fund[1] if fund else stand
            continue
        teile = [t.strip() for t in zeile.split("|")]
        if len(teile) < 4 or not teile[3]:
            continue
        tag, status, art, name = teile[:4]
        try:
            offen = re.fullmatch(r"\d{4}(-Q[1-4])?", tag)
            if not offen:
                date.fromisoformat(tag)
        except ValueError:
            print("Termin übersprungen:", zeile)
            continue
        liste.append({"t": tag, "f": int(status == "fest"), "a": art, "n": name,
                      "z": teile[4] if len(teile) > 4 else "", "o": int(bool(offen))})
    return sorted(liste, key=lambda x: (x["o"], x["t"])), stand


def kalender(liste, text, falten):
    """Eine Kalenderdatei je Termin, Erinnerung am Vortag um 10 Uhr"""
    for i, x in enumerate(liste):
        if x["o"]:
            continue
        tag = date.fromisoformat(x["t"])
        schluessel = re.sub(r"[^a-z0-9]+", "-", f"{x['t']}-{x['n']}".lower()).strip("-")
        name = text(x["n"] + ("" if x["f"] else " (noch unsicher)"))
        zeilen = [
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ebay-melder//DE", "METHOD:PUBLISH",
            "BEGIN:VEVENT", f"UID:{schluessel}@ebay-melder",
            f"DTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}",
            f"DTSTART;VALUE=DATE:{tag:%Y%m%d}", f"DTEND;VALUE=DATE:{tag + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:📅 {name}", f"DESCRIPTION:{text(x['z'])}", "TRANSP:TRANSPARENT",
            "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{name}", "TRIGGER:-PT14H",
            "END:VALARM", "END:VEVENT", "END:VCALENDAR",
        ]
        x["k"] = f"kalender/t{i}-{x['t']}.ics"
        with open("_site/" + x["k"], "w", encoding="utf-8", newline="") as f:
            f.write("\r\n".join(map(falten, zeilen)) + "\r\n")


def baue(preise, abruf, seite, text, falten):
    """Alle Daten für markt.html, Fehler halten die Webseite nie auf"""
    ergebnis = {"stand": (preise or {}).get("stand", ""), "trends": {}, "termine": [], "tstand": "",
                "vor": {"stand": "", "sets": []}}
    fotos = {}
    try:
        tage = verlauf(preise, lambda: abruf(f"{seite}verlauf.json?t={int(time.time())}"), abruf)
        with open("_site/verlauf.json", "w", encoding="utf-8") as f:
            json.dump(tage, f, separators=(",", ":"))
        if preise and tage:
            listen = {str(n): trends(preise, tage, n) for n in SPANNEN}
            try:
                fotos = bilder.lade(preise, katalog.einteilen(preise["p"]), abruf, seite)
            except Exception as fehler:  # ohne Bilder zeigt die Seite die gelben Symbole
                print("Bilder übersprungen:", repr(fehler))
                fotos = {}
            ergebnis["p"] = produkte(preise, tage, listen, fotos)
            ergebnis["tage"] = list(tage)
            ergebnis["trends"] = listen
            ergebnis["von"] = {str(n): vergleichstag(preise, tage, n) for n in SPANNEN}
            katalog.baue(preise, tage, fotos)
    except Exception as fehler:
        print("Trends übersprungen:", repr(fehler))
    try:
        ergebnis["vor"] = neuheiten.baue(preise, fotos)
    except Exception as fehler:
        print("Neuheiten übersprungen:", repr(fehler))
    try:
        liste, ergebnis["tstand"] = termine()
        kalender(liste, text, falten)
        ergebnis["termine"] = liste
    except Exception as fehler:
        print("Termine übersprungen:", repr(fehler))
    return ergebnis
