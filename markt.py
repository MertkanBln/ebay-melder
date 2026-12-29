"""Reiter Markt: Preis-Trends von Cardmarket und Termine aus termine.txt"""
import json
import re
import time
from datetime import date, datetime, timedelta, timezone

from gemeinsam import SETS, wortform

SPIEGEL = "https://raw.githubusercontent.com/ZyzyThePizi/pokemon-price-data/main/prices/"
ARTEN = [(" Booster Box (18 Boosters)", "18er Display"), (" Booster Box", "Display"),
         (" Elite Trainer Box", "Top-Trainer-Box"), (" Booster Bundle", "Boosterbundle")]
TAGE = 35  # so viele Tage bleiben gespeichert
BINDESTRICH = {"delta reign": "Delta-Herrschaft", "mega evolution": "Mega-Entwicklung",
               "30th celebration": "30 Jahre", "obsidian flames": "Obsidianflammen"}


def deutsch(name):
    """Deutscher Set-Name, sonst bleibt der englische"""
    n = wortform(name).strip()
    if n in BINDESTRICH:
        return BINDESTRICH[n]
    for d, e in SETS.items():
        if e == n:
            return " ".join(w if w in ("im", "in", "der", "des", "und") else w.capitalize()
                            for w in d.split())
    kern = name.rsplit(" ", 1)[0]  # "Paradox Rift Roaring Moon": nur das Set übersetzen
    anfang = deutsch(kern) if " " in name else name
    return anfang + name[len(kern):] if anfang != kern and " " in name else name


def auswahl(liste):
    """Displays, Top-Trainer-Boxen und Bundles der Sets, die es auch bei uns gibt"""
    def teil(name):
        return next(((name[:-len(e)], a) for e, a in ARTEN if name.endswith(e)), None)

    hier = {teil(p[1])[0] for p in liste
            if p[1].endswith((" Elite Trainer Box", " Booster Bundle"))}
    funde = {}
    for p in liste:
        t = teil(p[1])
        if t and t[0] in hier and "Center" not in t[0]:
            funde[p[0]] = t
    return funde


def verlauf(preise, lade, abruf):
    """{Tag: {Produktnummer: Cent}} der letzten Wochen, fehlende Tage werden nachgeholt"""
    try:
        alt = lade()
    except Exception:
        alt = {}
    if not preise:
        return alt
    heute = date.fromisoformat(preise["stand"])
    grenze = (heute - timedelta(days=TAGE)).isoformat()
    tage = {t: w for t, w in alt.items() if grenze <= t <= heute.isoformat()}
    ids = auswahl(preise["p"])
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


def trends(preise, tage, spanne):
    """Die größten Gewinner und Verlierer, nur Produkte, die regelmäßig verkauft werden"""
    if not preise or not tage:
        return None
    ende = date.fromisoformat(preise["stand"])
    # der Vergleichstag darf höchstens zwei Tage danebenliegen
    start = next((t for t in ((ende - timedelta(days=spanne - i)).isoformat() for i in (0, -1, 1, -2, 2))
                  if t in tage), None)
    if not start:
        return None
    zeit = [t for t in tage if start <= t <= ende.isoformat()]
    liste = []
    for nummer, (name, art) in auswahl(preise["p"]).items():
        kurve = [tage[t][str(nummer)] for t in zeit if str(nummer) in tage[t]]
        if (str(nummer) not in tage[start] or len(kurve) < len(zeit) * 0.8
                or not 2000 <= kurve[0] or kurve[-1] > 100000 or len(set(kurve)) < 5):
            continue
        prozent = (kurve[-1] / kurve[0] - 1) * 100
        if abs(prozent) >= 1:
            liste.append([deutsch(name), art, kurve[-1], round(prozent, 1), kurve, nummer])
    liste.sort(key=lambda x: x[3])
    return {"auf": [x for x in liste[::-1] if x[3] > 0][:10],
            "ab": [x for x in liste if x[3] < 0][:10], "von": start}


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
    ergebnis = {"stand": (preise or {}).get("stand", ""), "trends": {}, "termine": [], "tstand": ""}
    try:
        tage = verlauf(preise, lambda: abruf(f"{seite}verlauf.json?t={int(time.time())}"), abruf)
        with open("_site/verlauf.json", "w", encoding="utf-8") as f:
            json.dump(tage, f, separators=(",", ":"))
        ergebnis["trends"] = {str(n): trends(preise, tage, n) for n in (7, 14)}
    except Exception as fehler:
        print("Trends übersprungen:", repr(fehler))
    try:
        liste, ergebnis["tstand"] = termine()
        kalender(liste, text, falten)
        ergebnis["termine"] = liste
    except Exception as fehler:
        print("Termine übersprungen:", repr(fehler))
    return ergebnis
