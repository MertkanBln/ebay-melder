import base64
import json
import os
import urllib.parse
import urllib.request

SUCHEN = {
    "Knock Out Kollektion": "(Pokemon,Pokémon) Knock Out (Kollektion,Collection)",
    "Knockout Kollektion": "(Pokemon,Pokémon) Knockout (Kollektion,Collection)",
    "Liberlo/Cinderace Tin": "(Cinderace,Liberlo) Tin",
    "Gortrom/Rillaboom Tin": "(Rillaboom,Gortrom) Tin",
    "Intelleon/Inteleon Tin": "(Inteleon,Intelleon) Tin",
}
DATEI = "gesehen.json"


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


def suche(token, begriff):
    werte = urllib.parse.urlencode({
        "q": begriff,
        "sort": "newlyListed",
        "limit": 100,
        "filter": "buyingOptions:{FIXED_PRICE|AUCTION}",
    })
    kopf = {
        "Authorization": "Bearer " + token,
        "X-EBAY-C-MARKETPLACE-ID": "EBAY_DE",
    }
    url = "https://api.ebay.com/buy/browse/v1/item_summary/search?" + werte
    return abruf(url, kopf=kopf).get("itemSummaries", [])


def push(titel, text, link=None):
    nachricht = {
        "topic": os.environ["NTFY_TOPIC"].strip(),
        "title": titel,
        "message": text,
    }
    if link:
        nachricht["click"] = link
    abruf("https://ntfy.sh/", json.dumps(nachricht).encode(),
          {"Content-Type": "application/json"})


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
            if not neue_suche:
                meldungen.append((name, a))

if start:
    push("Neue Suche aktiv", "\n".join(start))
for name, a in meldungen[:10]:
    preis = a.get("price") or a.get("currentBidPrice") or {}
    text = f"{a['title']}\n{preis.get('value', '?')} {preis.get('currency', '')}"
    push(f"Neu: {name}", text, a.get("itemWebUrl"))
if len(meldungen) > 10:
    push("Noch mehr", f"{len(meldungen) - 10} weitere neue Angebote.")

stand["suchen"] = list(SUCHEN.values())
stand["ids"] = stand["ids"][-10000:]
with open(DATEI, "w") as f:
    json.dump(stand, f)
print(f"{len(meldungen)} neu")
