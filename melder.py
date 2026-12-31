import base64
import json
import os
import re
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

import fotosuche
import neuheiten
import tippfehler as tipp
from gemeinsam import (TIPP_ALLGEMEIN, TIPP_NAME, TIPP_WORTE, berichtigt, cm_produkt,
                       ist_deal, ist_neu, mit_auswahl, namen_liste, push_modi, tippfehler,
                       wunschpreise)

# Nur Ersatz, falls produkte.txt fehlt. Neue Produkte bitte dort eintragen.
SUCHEN = {
    "Knock Out Kollektion": "(Pokemon,Pokémon) Knock Out (Kollektion,Collection)",
    "Knockout Kollektion": "(Pokemon,Pokémon) Knockout (Kollektion,Collection)",
    "Liberlo/Cinderace Tin": "(Cinderace,Liberlo) Tin",
    "Gortrom/Rillaboom Tin": "(Rillaboom,Gortrom) Tin",
    "Intelleon/Inteleon Tin": "(Inteleon,Intelleon) Tin",
}
DATEI = "gesehen.json"

# Titel mit diesen Mustern werden nicht gemeldet und auf der Seite ausgeblendet
AUSBLENDEN = [
    r"(?<!keine )\bleere?[rsnm]?\b", r"\bempty\b", r"\bohne (karten|booster|inhalt)\b",
    r"\bno (cards|packs|boosters)\b", r"\beinzelkarten?\b", r"\bsingle cards?\b",
    r"\bproxy\b", r"(?<!mit )(?<!inkl )(?<!inkl\. )(?<!inklusive )\bcode ?(card|karte)s?\b",
    r"(?<!mit )(?<!inkl )(?<!inkl\. )(?<!inklusive )\bacryl", r"\bnur (die )?(verpackung|umverpackung|karton|dose)\b", r"\bschutzhülle",
    r"\b(psa|cgc|bgs)\b", r"\bswsh ?\d{2,3}\b", r"\b\d{2,3}/\d{2,3}\b",
]

# Auktions-Wecker: Minuten vor Ende stehen in wecker.txt (z. B. 30 oder 60, 10)
# 0 schaltet den Wecker aus
WECKER_DATEI = "wecker.txt"
STANDARD = [30]
VORLAUF = 12 * 3600  # so viele Sekunden vorher wird der Wecker gestellt
PRUEF_ABSTAND = 50 * 60  # Auktionen nur etwa einmal pro Stunde abfragen


def abruf(url, daten=None, kopf=None, versuche=1):
    for nummer in range(1, versuche + 1):
        try:
            anfrage = urllib.request.Request(url, data=daten, headers=kopf or {})
            with urllib.request.urlopen(anfrage, timeout=30) as antwort:
                return json.load(antwort)
        except OSError as fehler:
            code = getattr(fehler, "code", 500)
            if nummer == versuche or (code < 500 and code != 429):
                raise
            time.sleep(10 * nummer)


def lade_produkte():
    """Liest produkte.txt: Name | Suchwörter | Cardmarket-Link"""
    liste, schon = [], set()
    try:
        with open("produkte.txt", encoding="utf-8-sig") as f:
            zeilen = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        zeilen = []
    for zeile in zeilen:
        teile = [t.strip() for t in zeile.split("|") if not t.strip().startswith(("push=", "bis="))]
        if not teile[0] or teile[0].startswith("#"):
            continue
        teile += [""] * 3
        link = next((t for t in teile[1:] if t.startswith("https://")), "")
        begriff = teile[1] if not teile[1].startswith("https://") else ""
        begriff = begriff or teile[0]
        if "(" not in begriff:
            begriff = re.sub(r"pok[eé]mon", "(Pokemon,Pokémon)", begriff,
                             flags=re.IGNORECASE)
        if begriff[:100] not in schon:
            schon.add(begriff[:100])
            liste.append((teile[0], begriff[:100], link))
    if not liste:
        liste = [(n, b, "") for n, b in SUCHEN.items()]
    return liste[:12]


def hole_token():
    paar = os.environ["EBAY_APP_ID"].strip() + ":" + os.environ["EBAY_CERT_ID"].strip()
    kopf = {
        "Authorization": "Basic " + base64.b64encode(paar.encode()).decode(),
        "Content-Type": "application/x-www-form-urlencoded",
    }
    daten = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "scope": "https://api.ebay.com/oauth/api_scope",
    }).encode()
    url = "https://api.ebay.com/identity/v1/oauth2/token"
    return abruf(url, daten, kopf, versuche=3)["access_token"]


def suche(token, begriff, sortierung="newlyListed", arten="FIXED_PRICE|AUCTION"):
    werte = urllib.parse.urlencode({
        "q": begriff,
        "sort": sortierung,
        "limit": 100,
        "filter": "buyingOptions:{" + arten + "}",
    })
    kopf = {
        "Authorization": "Bearer " + token,
        "X-EBAY-C-MARKETPLACE-ID": "EBAY_DE",
        # allgemeine Berliner Postleitzahl, damit eBay den Versand berechnet
        "X-EBAY-C-ENDUSERCTX": "contextualLocation=country%3DDE%2Czip%3D10115",
    }
    url = "https://api.ebay.com/buy/browse/v1/item_summary/search?" + werte
    return abruf(url, kopf=kopf, versuche=3).get("itemSummaries", [])


def unpassend(titel):
    return any(re.search(m, titel, re.IGNORECASE) for m in AUSBLENDEN)


def push(titel, text, link=None, wann=None, bild=None):
    nachricht = {
        "topic": os.environ["NTFY_TOPIC"].strip(),
        "title": titel,
        "message": text,
    }
    if link:
        nachricht["click"] = link
    if bild:
        nachricht["attach"] = bild
        nachricht["filename"] = "bild.jpg"
    if wann:  # ntfy stellt die Nachricht erst zu dieser Zeit zu
        nachricht["delay"] = str(int(wann))
    abruf("https://ntfy.sh/", json.dumps(nachricht).encode(),
          {"Content-Type": "application/json"})


def lade_ruhe():
    """Liest ruhe.txt, z. B. 0-8. Ergebnis: Minuten seit Mitternacht oder None"""
    try:
        with open("ruhe.txt", encoding="utf-8-sig") as f:
            text = " ".join(z for z in f.read().splitlines()
                            if not z.lstrip().startswith("#"))
    except (OSError, UnicodeDecodeError):
        return None
    zeiten = [(int(h) % 24) * 60 + int(m or 0)
              for h, m in re.findall(r"(\d{1,2})(?::(\d{2}))?", text)]
    if "aus" in text.lower() or len(zeiten) < 2 or zeiten[0] == zeiten[1]:
        return None
    return zeiten[0], zeiten[1]


def ist_ruhe():
    ruhe = lade_ruhe()
    if not ruhe:
        return False
    jetzt = datetime.now(ZoneInfo("Europe/Berlin"))
    minute = jetzt.hour * 60 + jetzt.minute
    von, bis = ruhe
    return von <= minute < bis if von < bis else minute >= von or minute < bis


LAENDER = {
    "DE": "Deutschland", "AT": "Österreich", "FR": "Frankreich",
    "IT": "Italien", "ES": "Spanien", "NL": "Niederlande", "BE": "Belgien",
    "PL": "Polen", "GB": "Großbritannien", "US": "USA", "CH": "Schweiz",
    "JP": "Japan", "CN": "China",
}


def geld(wert):
    return f"{wert:.2f}".replace(".", ",") + " €"


def gesamtpreis(a):
    preis = a.get("currentBidPrice") or a.get("price") or {}
    kosten = [float(o["shippingCost"]["value"])
              for o in a.get("shippingOptions") or []
              if (o.get("shippingCost") or {}).get("value") is not None
              and o["shippingCost"].get("currency", "EUR") == "EUR"]
    return float(preis.get("value", 0)) + (min(kosten) if kosten else 0)


def morgenmeldung(nacht, gefunden):
    """Fasst zusammen, was in der Nachtruhe dazukam und noch online ist"""
    gruppen = {}
    deals = 0
    for artikel_id, name, *deal in nacht:
        if artikel_id in gefunden:
            gruppen.setdefault(name, []).append(gesamtpreis(gefunden[artikel_id]))
            deals += bool(deal and deal[0])
    anzahl = sum(len(p) for p in gruppen.values())
    if not anzahl:
        return
    wort = "neues Angebot" if anzahl == 1 else "neue Angebote"
    zeilen = [f"{name}: {len(p)}, ab {geld(min(p))}" for name, p in gruppen.items()]
    feuer = f", {deals} 🔥" if deals else ""
    push(f"☀️ {anzahl} {wort} in der Nachtruhe{feuer}",
         "\n".join(zeilen) + "\nAntippen öffnet deine Seite",
         "https://mertkanbln.github.io/ebay-melder/")


CM_NAMEN = None


def cm_vergleich(a):
    """(Cardmarket-Preis, Gesamtpreis, ist Schnäppchen) oder None, wenn unklar"""
    global CM_NAMEN
    if mit_auswahl(a):
        return None
    if CM_NAMEN is None:  # Preise nur laden, wenn es wirklich etwas Neues gibt
        try:
            CM_NAMEN = namen_liste(abruf("https://mertkanbln.github.io/ebay-melder/"
                                         f"preise.json?t={int(time.time())}"))
        except (OSError, ValueError, KeyError) as fehler:
            print("Keine Cardmarket-Preise:", fehler)
            CM_NAMEN = {}
    p = cm_produkt(a.get("_richtig") or a["title"], CM_NAMEN) if CM_NAMEN else None
    versand = [o for o in a.get("shippingOptions") or []
               if (o.get("shippingCost") or {}).get("value") is not None
              and o["shippingCost"].get("currency", "EUR") == "EUR"]
    if not p or not versand:
        return None
    wert, gesamt = p[2] / 100, gesamtpreis(a)
    auktion = "AUCTION" in a.get("buyingOptions", [])
    if gesamt / wert > 4 or not auktion and gesamt / wert < 0.4:
        return None
    return wert, gesamt, not auktion and ist_neu(a) and ist_deal(gesamt, wert)


def beschreibe(name, a):
    """Titel und Text der Nachricht für ein neues Angebot"""
    auktion = "AUCTION" in a.get("buyingOptions", [])
    preis = (a.get("currentBidPrice") if auktion else None) or a.get("price") or {}
    wert = float(preis.get("value", 0))
    kosten = [float(o["shippingCost"]["value"])
              for o in a.get("shippingOptions") or []
              if (o.get("shippingCost") or {}).get("value") is not None
              and o["shippingCost"].get("currency", "EUR") == "EUR"]
    if kosten:
        porto = min(kosten)
        titel = f"{name}: {geld(wert + porto)} gesamt"
        zeile = f"{geld(wert)} + {geld(porto)} Versand" if porto else "Versand gratis"
    else:
        titel = f"{name}: {geld(wert)}"
        zeile = "Versand: siehe eBay"
    land = (a.get("itemLocation") or {}).get("country", "")
    art = "Sofort-Kauf"
    if auktion:
        art = "Auktion"
        if a.get("itemEndDate"):
            ende = datetime.fromisoformat(a["itemEndDate"].replace("Z", "+00:00"))
            ende = ende.astimezone(ZoneInfo("Europe/Berlin"))
            art += ende.strftime(" bis %d.%m., %H:%M Uhr")
    text = f"{a['title']}\n{zeile}\n{art}"
    if a.get("_richtig"):
        titel = f"✏️ {titel}"
    if a.get("_bild"):
        titel = f"📷 {titel.removeprefix('✏️ ')}"
    vergleich = cm_vergleich(a)
    if vergleich:
        cm, gesamt, deal = vergleich
        weniger = cm - gesamt
        if deal:
            titel = f"🔥 {geld(weniger)} unter Cardmarket"
            text = (f"{a['title']}\n{geld(gesamt)} gesamt · Cardmarket {geld(cm)}\n{art}")
        elif auktion and weniger > 0:
            text += f"\nGebot gerade {geld(weniger)} unter Cardmarket"
        else:
            text += f"\n{geld(abs(weniger))} {'unter' if weniger > 0 else 'über'} Cardmarket"
    if a.get("_fehler"):
        text += (f"\n✏️ {'Großer' if tipp.gross(a['_fehler']) else 'Kleiner'} Fehler: "
                 + ", ".join(f"{f} → {r}" for f, r in a["_fehler"]))
    if a.get("_bild"):
        text += "\n📷 Per Bild gefunden"
    if land:
        text += f"\n📍 {LAENDER.get(land, land)}"
    return titel, text


STOERUNG = "⚠️ Melder-Störung"


def alarm(text):
    """Meldet eine Störung, aber höchstens etwa alle 12 Stunden"""
    if ist_ruhe():
        return  # besteht die Störung weiter, kommt der Alarm nach der Ruhe
    try:
        thema = os.environ["NTFY_TOPIC"].strip()
        url = f"https://ntfy.sh/{thema}/json?poll=1&since=12h"
        with urllib.request.urlopen(url, timeout=30) as antwort:
            for zeile in antwort.read().decode().splitlines():
                if zeile and json.loads(zeile).get("title") == STOERUNG:
                    return
        push(STOERUNG, text,
             "https://github.com/MertkanBln/ebay-melder/actions")
    except Exception as fehler:
        print("Alarm nicht gesendet:", fehler)


def bei_absturz(art, fehler, spur):
    traceback.print_exception(art, fehler, spur)
    alarm(f"Die eBay-Suche ist fehlgeschlagen ({art.__name__}: {fehler}). "
          "Bis das behoben ist, kommen keine neuen Angebote.")


sys.excepthook = bei_absturz


def pruefe_seite():
    """Einmal pro Stunde: Wird die Webseite noch neu gebaut?"""
    url = f"https://mertkanbln.github.io/ebay-melder/stand.json?t={int(time.time())}"
    try:
        zeit = abruf(url).get("zeit")
    except (OSError, ValueError):
        return
    if zeit and time.time() - zeit > 12 * 3600:
        alarm("Deine Webseite wurde seit über 12 Stunden nicht aktualisiert.")


def lade_minuten():
    try:
        with open(WECKER_DATEI, encoding="utf-8") as f:
            zahlen = [int(z) for z in re.findall(r"\d+", f.read())]
    except (OSError, UnicodeDecodeError):
        return STANDARD
    if not zahlen:
        return STANDARD
    return sorted({min(z, 600) for z in zahlen if z > 0}, reverse=True)[:3]


def stelle_wecker(token, stand, minuten):
    jetzt = time.time()
    if jetzt - stand.get("wecker_zeit", 0) < PRUEF_ABSTAND:
        return 0
    gestellt = stand.setdefault("wecker", [])
    anzahl = 0
    for name, begriff, _ in PRODUKTE:
        for a in suche(token, begriff, "endingSoonest", "AUCTION"):
            if (a["itemId"] in gestellt or not a.get("itemEndDate")
                    or unpassend(a["title"])):
                continue
            ende = datetime.fromisoformat(a["itemEndDate"].replace("Z", "+00:00"))
            rest = ende.timestamp() - jetzt
            if rest < 120 or rest > VORLAUF:
                continue
            uhr = ende.astimezone(ZoneInfo("Europe/Berlin")).strftime("%H:%M")
            zeiten = [ende.timestamp() - m * 60 for m in minuten]
            # schon verpasste Zeiten: stattdessen einmal sofort melden
            zeiten = [z for z in zeiten if z > jetzt + 30] or [None]
            geklappt = False
            for wann in zeiten:
                try:
                    push(f"⏰ Auktion endet um {uhr} Uhr",
                         f"{a['title']}\nAntippen für den aktuellen Preis",
                         a.get("itemWebUrl"), wann)
                    geklappt = True
                except urllib.error.HTTPError as fehler:
                    print("Wecker nicht gestellt:", fehler.code)
            if geklappt:
                gestellt.append(a["itemId"])
                anzahl += 1
    stand["wecker"] = gestellt[-2000:]
    stand["wecker_zeit"] = int(jetzt)
    return anzahl


TIPP_JE_STUNDE = 5  # schont das Tageslimit von eBay


def tippfehler_suchen():
    """Einmal pro Stunde: Angebote mit vertippten Titeln, z. B. Pokemn"""
    auftraege = [(TIPP_NAME, TIPP_ALLGEMEIN, TIPP_WORTE)]
    auftraege += [(name, *tippfehler(begriff)) for name, begriff, _ in PRODUKTE]
    # dazu reihum einige allgemeine Suchen nach falsch geschriebenen Sets und Produkten
    pakete, nr = tipp.pakete(), stand.get("tipp_nr", 0)
    dran = [pakete[(nr + i) % len(pakete)] for i in range(TIPP_JE_STUNDE)]
    auftraege += [(TIPP_NAME, *p) for p in dran]
    stand["tipp_nr"] = (nr + TIPP_JE_STUNDE) % len(pakete)
    bekannt, dabei = set(stand.get("tippsuchen", [])), []
    for name, begriff, worte in auftraege:
        if not begriff or begriff in dabei:
            continue
        dabei.append(begriff)
        for a in suche(token, begriff):
            if not berichtigt(a["title"], worte) or unpassend(a["title"]):
                continue
            if name == TIPP_NAME and not tipp.VERSIEGELT.search(berichtigt(a["title"], worte)):
                continue
            a["_fehler"] = tipp.fehler(a["title"], worte)
            a["_richtig"] = tipp.verbessert(a["title"], a["_fehler"])
            gefunden.setdefault(a["itemId"], a)
            if a["itemId"] in gesehen:
                continue
            gesehen.add(a["itemId"])
            stand["ids"].append(a["itemId"])
            if begriff in bekannt:  # beim allerersten Mal nur merken
                meldungen.append((name, a))
    ruhend = {p[0] for p in pakete} & bekannt  # heute schon gesucht, nur gerade nicht dran
    stand["tippsuchen"] = dabei + sorted(ruhend - set(dabei))
    stand["tipp_zeit"] = int(time.time())


def bilder_suchen():
    """Alle 15 Minuten: Angebote zu den Produkten, die eBay nur über das Foto findet"""
    if not fotosuche.reicht(UEBRIG):
        print("Bildersuche wartet, eBay-Abfragen sind knapp:", UEBRIG)
        return
    kopf = {"Authorization": "Bearer " + token, "X-EBAY-C-MARKETPLACE-ID": "EBAY_DE",
            "X-EBAY-C-ENDUSERCTX": "contextualLocation=country%3DDE%2Czip%3D10115"}
    produkte = {}
    for name, begriff, link in PRODUKTE:
        p = produkte.setdefault(name.replace("Knockout", "Knock Out"), {"name": name, "b": [], "l": "", "t": []})
        p["b"].append(begriff)
        p["l"] = p["l"] or link.rsplit("/", 1)[-1].replace("-", " ")
        p["t"] += VORLAGEN.get(begriff, [])
    bekannt, dabei, nr, funde = set(stand.get("fotosuchen", [])), [], stand.get("foto_nr", 0), 0
    for schluessel, p in produkte.items():
        foto = fotosuche.vorlage(p["t"], unpassend, nr)
        if not foto:
            continue  # noch kein Angebot mit Foto da, beim nächsten Mal wieder versuchen
        try:
            sicher, _ = fotosuche.sortiere(fotosuche.suche(foto, kopf), p["b"], unpassend, set(gefunden), p["l"])
        except (OSError, ValueError) as fehler:
            print("Bildersuche übersprungen:", repr(fehler)[:80])
            if getattr(fehler, "code", 0) == 429:
                break
            if schluessel in bekannt:
                dabei.append(schluessel)
            continue
        dabei.append(schluessel)
        for a in sicher:
            gefunden.setdefault(a["itemId"], a)
            if a["itemId"] in gesehen:
                continue
            gesehen.add(a["itemId"])
            stand["ids"].append(a["itemId"])
            funde += 1
            if schluessel in bekannt and fotosuche.ist_neu(a):  # beim allerersten Mal nur merken
                meldungen.append((p["name"], a))
    stand["fotosuchen"] = sorted(set(dabei) | (bekannt & set(produkte)))
    stand["foto_nr"] = (nr + 1) % 60
    stand["foto_zeit"] = int(time.time())
    print("Bildersuche:", len(dabei), "Produkte,", funde, "neu gefunden")


def will_push(name, a):
    """Beachtet die Auswahl bei ＋ Produkt: alle, nur Deals oder kein Push"""
    modus = MODI.get(name, "deals" if name == TIPP_NAME else "alle")
    if modus == "aus":
        return False
    if name in GRENZEN and gesamtpreis(a) > GRENZEN[name] + 0.001:  # Wunschpreis, mit Versand
        return False
    if modus == "deals":
        vergleich = cm_vergleich(a)
        return bool(vergleich and vergleich[2])
    return True


UEBRIG = None  # eBay-Abfragen laut Wächter
GEDULD = 10 * 60  # so lange darf der Wächter brauchen, bevor der Melder selbst klingelt


def lade_waechter():
    """(läuft, Nummern): Was hat der Wächter bei Cloudflare schon gemeldet?
    Ohne Adresse (Geheimnis WAECHTER_URL) oder ohne Lebenszeichen arbeitet der Melder wie immer allein."""
    global GEDULD, UEBRIG
    adresse = os.environ.get("WAECHTER_URL", "").strip().rstrip("/")
    if adresse and "://" not in adresse:
        adresse = "https://" + adresse
    if not adresse.startswith("https://"):
        return False, set()
    try:
        a = abruf(f"{adresse}/stand.json?t={int(time.time())}", kopf={"User-Agent": "DealBaer/1.0"})
        alter = time.time() - a["zeit"]
        if alter < 1800:
            UEBRIG = a.get("uebrig")
        if alter < a["takt"] * 60 + 240:
            if time.time() - stand.get("waechter", 0) > 3000:  # nicht bei jedem Lauf speichern
                stand["waechter"] = int(time.time())
            GEDULD = max(GEDULD, (a["takt"] + 6) * 60)  # prüft er seltener, länger warten
            return True, set(a["ids"])
        print(f"Wächter: letztes Lebenszeichen vor {alter / 60:.0f} Min")
    except (OSError, ValueError, KeyError, TypeError) as fehler:
        print("Wächter nicht erreichbar:", repr(fehler)[:100])
    if stand.get("waechter") and time.time() - stand["waechter"] > 7200:
        alarm("Der Wächter bei Cloudflare meldet sich seit mindestens einer Stunde nicht. "
              "Der normale Melder übernimmt und prüft wieder alle 5 Minuten.")
    return False, set()


PRODUKTE = lade_produkte()
MODI, GRENZEN = push_modi(), wunschpreise()
stand = {"ids": [], "suchen": []}
if os.path.exists(DATEI):
    with open(DATEI) as f:
        alt = json.load(f)
    stand = {"ids": alt, "suchen": []} if isinstance(alt, list) else alt

token = hole_token()
gesehen = set(stand["ids"])
meldungen = []
start = []
gefunden = {}

WACHT, GEMELDET = lade_waechter()
stand["ids"] += sorted(GEMELDET - gesehen)  # sofort merken, falls der Wächter später ausfällt
gesehen |= GEMELDET
WACHT = WACHT and not ist_ruhe()  # in der Ruhe sammelt der Melder für die Zusammenfassung
warte = {i: z for i, z in stand.get("warte", {}).items() if time.time() - z < 86400}
# Läuft der Wächter, reicht als Reserve eine Prüfung pro Viertelstunde
nur_reserve = (WACHT and not stand.get("nacht") and time.time() - stand.get("voll", 0) < 13 * 60
               and all(begriff in stand["suchen"] for _, begriff, _ in PRODUKTE))
VORLAGEN = {}  # Suche: Treffer, daraus kommen die Fotos für die Bildersuche
for name, begriff, _ in [] if nur_reserve else PRODUKTE:
    treffer = suche(token, begriff)
    VORLAGEN[begriff] = treffer
    neue_suche = begriff not in stand["suchen"]
    if neue_suche:
        start.append(f"{name}: {len(treffer)}")
    for a in treffer:
        gefunden[a["itemId"]] = a
        if a["itemId"] not in gesehen:
            if WACHT and not neue_suche:
                # dem Wächter Zeit lassen, erst danach selbst melden
                if time.time() - warte.setdefault(a["itemId"], int(time.time())) < GEDULD:
                    continue
            warte.pop(a["itemId"], None)
            gesehen.add(a["itemId"])
            stand["ids"].append(a["itemId"])
            if not neue_suche and not unpassend(a["title"]):
                meldungen.append((name, a))


def sende(*werte, **mehr):
    """Wie push, aber ohne Absturz, wenn ntfy gerade nicht annimmt"""
    try:
        push(*werte, **mehr)
        return True
    except OSError as fehler:
        print("Nachricht nicht gesendet:", fehler)
        return False


if start:
    sende("Neue Suche aktiv", "\n".join(start))
if (time.time() - stand.get("tipp_zeit", 0) > 3300
        or stand.get("nacht") and not ist_ruhe()):  # für die Morgen-Zusammenfassung
    try:
        tippfehler_suchen()
    except OSError as fehler:
        print("Tippfehler-Suche übersprungen:", fehler)
if fotosuche.an() and VORLAGEN and (time.time() - stand.get("foto_zeit", 0) > fotosuche.ABSTAND
                                    or stand.get("nacht") and not ist_ruhe()):  # für die Morgen-Zusammenfassung
    try:
        bilder_suchen()
    except Exception as fehler:  # darf die normale Suche nie aufhalten
        print("Bildersuche übersprungen:", repr(fehler)[:100])
neu = len(meldungen)
meldungen = [(name, a) for name, a in meldungen if will_push(name, a)]
if ist_ruhe():
    # nur Artikelnummer und Produktname merken
    stand["nacht"] = (stand.get("nacht", [])
                      + [[a["itemId"], name, int(bool((cm_vergleich(a) or [0] * 3)[2]))]
                         for name, a in meldungen])[-500:]
    meldungen = []
elif stand.get("nacht"):
    try:
        morgenmeldung(stand["nacht"], gefunden)
        stand["nacht"] = []
    except OSError as fehler:  # beim nächsten Lauf nochmal
        print("Zusammenfassung nicht gesendet:", fehler)
# Schnäppchen zuerst, falls viel auf einmal kommt
meldungen.sort(key=lambda m: not (cm_vergleich(m[1]) or [0] * 3)[2])
for nummer, (name, a) in enumerate(meldungen[:10]):
    titel, text = beschreibe(name, a)
    bild = (a.get("image") or {}).get("imageUrl")
    if not sende(titel, text, a.get("itemWebUrl"), bild=bild):
        # nur die noch nicht gesendeten kommen beim nächsten Lauf nochmal
        offen = {b["itemId"] for _, b in meldungen[nummer:]}
        stand["ids"] = [i for i in stand["ids"] if i not in offen]
        break
else:
    if len(meldungen) > 10:
        sende("Noch mehr", f"{len(meldungen) - 10} weitere neue Angebote.")

# Neue Sets und Vorbestellungen aus sets.txt und vorbestellen.txt, in der Ruhe erst danach
if not ist_ruhe():
    try:
        nachrichten, merken = neuheiten.meldungen(stand.get("neuheiten"))
        if all([sende(t, x + "\nAntippen öffnet DealBär",
                      "https://mertkanbln.github.io/ebay-melder/markt.html#vorbestellen") for t, x in nachrichten]):
            stand["neuheiten"] = merken
    except Exception as fehler:  # darf die Suche nie aufhalten
        print("Neuheiten übersprungen:", repr(fehler)[:100])

wecker = 0
minuten = lade_minuten()
if minuten:
    try:
        wecker = stelle_wecker(token, stand, minuten)
    except OSError as fehler:
        print("Auktions-Wecker übersprungen:", fehler)

if time.time() - stand.get("lauf", 0) > 3300:
    pruefe_seite()
    stand["lauf"] = int(time.time())
if not nur_reserve:
    stand["suchen"] = [begriff for _, begriff, _ in PRODUKTE]
    if WACHT:
        stand["voll"] = int(time.time())
if warte or "warte" in stand:
    stand["warte"] = warte
stand["ids"] = stand["ids"][-10000:]
with open(DATEI, "w") as f:
    json.dump(stand, f)
print("Wächter läuft" + (", nur Reserve" if nur_reserve else ", alles geprüft") if WACHT else "Ohne Wächter")
print(f"{neu} neu, {wecker} Wecker gestellt, Minuten vorher: {minuten}")
