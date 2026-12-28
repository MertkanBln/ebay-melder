import base64
import json
import os
import urllib.parse
import urllib.request

SUCHE = "Pokemon Knock Out Kollektion"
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


def suche():
    werte = urllib.parse.urlencode({
        "q": SUCHE,
        "sort": "newlyListed",
        "limit": 50,
        "filter": "buyingOptions:{FIXED_PRICE|AUCTION}",
    })
    kopf = {
        "Authorization": "Bearer " + hole_token(),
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


treffer = suche()
erster_lauf = not os.path.exists(DATEI)
gesehen = []
if not erster_lauf:
    with open(DATEI) as f:
        gesehen = json.load(f)

neu = [a for a in treffer if a["itemId"] not in gesehen]

if erster_lauf:
    push("Melder läuft", f"Test ok: {len(treffer)} Angebote gefunden.")
else:
    for a in neu[:10]:
        preis = a.get("price") or a.get("currentBidPrice") or {}
        text = f"{a['title']}\n{preis.get('value', '?')} {preis.get('currency', '')}"
        push("Neues Angebot", text, a.get("itemWebUrl"))
    if len(neu) > 10:
        push("Noch mehr", f"{len(neu) - 10} weitere neue Angebote.")

gesehen += [a["itemId"] for a in neu]
with open(DATEI, "w") as f:
    json.dump(gesehen[-5000:], f)
print(f"{len(treffer)} gefunden, {len(neu)} neu")
