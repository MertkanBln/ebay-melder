import ast, base64, html, json, os, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo


def abruf(url, daten=None, kopf=None):
    anfrage = urllib.request.Request(url, data=daten, headers=kopf or {})
    with urllib.request.urlopen(anfrage, timeout=30) as antwort:
        return json.load(antwort)


def lade_suchen():
    with open("melder.py", encoding="utf-8") as f:
        for k in ast.parse(f.read()).body:
            if isinstance(k, ast.Assign):
                if getattr(k.targets[0], "id", "") == "SUCHEN":
                    return ast.literal_eval(k.value)


def hole_token():
    paar = os.environ["EBAY_APP_ID"].strip()
    paar += ":" + os.environ["EBAY_CERT_ID"].strip()
    kopf = {}
    kopf["Authorization"] = "Basic " + base64.b64encode(paar.encode()).decode()
    kopf["Content-Type"] = "application/x-www-form-urlencoded"
    daten = {}
    daten["grant_type"] = "client_credentials"
    daten["scope"] = "https://api.ebay.com/oauth/api_scope"
    url = "https://api.ebay.com/identity/v1/oauth2/token"
    daten = urllib.parse.urlencode(daten).encode()
    return abruf(url, daten, kopf)["access_token"]


KOPF = {}
KOPF["Authorization"] = "Bearer " + hole_token()
KOPF["X-EBAY-C-MARKETPLACE-ID"] = "EBAY_DE"
BASIS = "https://api.ebay.com/buy/browse/v1/item_summary/search?"

gruppen = {}
for name, begriff in lade_suchen().items():
    gruppe = gruppen.setdefault(name.replace("Knockout", "Knock Out"), {})
    for start in range(0, 1000, 200):
        werte = {}
        werte["q"] = begriff
        werte["sort"] = "newlyListed"
        werte["limit"] = 200
        werte["offset"] = start
        werte["filter"] = "buyingOptions:{FIXED_PRICE|AUCTION}"
        antwort = abruf(BASIS + urllib.parse.urlencode(werte), kopf=KOPF)
        for a in antwort.get("itemSummaries", []):
            gruppe[a["itemId"]] = a
        if start + 200 >= antwort.get("total", 0):
            break

CSS = """
:root{color-scheme:dark}
body{margin:0;padding:16px;background:#0e1117;color:#eef;
font-family:-apple-system,sans-serif}
h1{margin:0;font-size:28px}
.stand{color:#8b93a7;margin:4px 0 14px}
input,select{width:100%;box-sizing:border-box;padding:12px;margin-bottom:8px;
border-radius:12px;border:1px solid #2a3040;background:#171b25;color:#eef;
