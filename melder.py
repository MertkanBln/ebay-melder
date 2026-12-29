import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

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
    r"\bleere?[rsnm]?\b", r"\bempty\b", r"\bohne (karten|booster|inhalt)\b",
    r"\bno (cards|packs|boosters)\b", r"\beinzelkarten?\b", r"\bsingle cards?\b",
    r"\bproxy\b", r"\bcode ?(card|karte)s?\b", r"\bacryl", r"\bschutzhülle",
    r"\b(psa|cgc|bgs)\b", r"\bswsh ?\d{2,3}\b", r"\b\d{2,3}/\d{2,3}\b",
]

# Auktions-Wecker: Minuten vor Ende stehen in wecker.txt (z. B. 30 oder 60, 10)
# 0 schaltet den Wecker aus
WECKER_DATEI = "wecker.txt"
STANDARD = [30]
VORLAUF = 12 * 3600  # so viele Sekunden vorher wird der Wecker gestellt
PRUEF_ABSTAND = 50 * 60  # Auktionen nur etwa einmal pro Stunde abfragen


def abruf(url, daten=None, kopf=None):
    anfrage = urllib.request.Request(url, data=daten, headers=kopf or {})
    with urllib.request.urlopen(anfrage, timeout=30) as antwort:
        return json.load(antwort)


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
    return abruf(url, daten, kopf)["access_token"]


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
    }
    url = "https://api.ebay.com/buy/browse/v1/item_summary/search?" + werte
    return abruf(url, kopf=kopf).get("itemSummaries", [])


def unpassend(titel):
    return any(re.search(m, titel, re.IGNORECASE) for m in AUSBLENDEN)


def push(titel, text, link=None, wann=None):
    nachricht = {
        "topic": os.environ["NTFY_TOPIC"].strip(),
        "title": titel,
        "message": text,
    }
    if link:
        nachricht["click"] = link
    if wann:  # ntfy stellt die Nachricht erst zu dieser Zeit zu
        nachricht["delay"] = str(int(wann))
    abruf("https://ntfy.sh/", json.dumps(nachricht).encode(),
          {"Content-Type": "application/json"})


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
    for name, begriff in SUCHEN.items():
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


stand = {"ids": [], "suchen": []}
if os.path.exists(DATEI):
    with open(DATEI) as f:
        alt = json.load(f)
    stand = {"ids": alt, "suchen": []} if isinstance(alt, list) else alt

token = hole_token()
gesehen = set(stand["ids"])
meldungen = []
start = []

for name, begriff in SUCHEN.items():
    treffer = suche(token, begriff)
    neue_suche = begriff not in stand["suchen"]
    if neue_suche:
        start.append(f"{name}: {len(treffer)}")
    for a in treffer:
        if a["itemId"] not in gesehen:
            gesehen.add(a["itemId"])
            stand["ids"].append(a["itemId"])
            if not neue_suche and not unpassend(a["title"]):
                meldungen.append((name, a))

if start:
    push("Neue Suche aktiv", "\n".join(start))
for name, a in meldungen[:10]:
    preis = a.get("price") or a.get("currentBidPrice") or {}
    text = f"{a['title']}\n{preis.get('value', '?')} {preis.get('currency', '')}"
    push(f"Neu: {name}", text, a.get("itemWebUrl"))
if len(meldungen) > 10:
    push("Noch mehr", f"{len(meldungen) - 10} weitere neue Angebote.")

wecker = 0
minuten = lade_minuten()
if minuten:
    try:
        wecker = stelle_wecker(token, stand, minuten)
    except OSError as fehler:
        print("Auktions-Wecker übersprungen:", fehler)

stand["suchen"] = list(SUCHEN.values())
stand["ids"] = stand["ids"][-10000:]
with open(DATEI, "w") as f:
    json.dump(stand, f)
print(f"{len(meldungen)} neu, {wecker} Wecker gestellt, Minuten vorher: {minuten}")
