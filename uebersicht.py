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
            if isinstance(k, ast.Assign) and getattr(k.targets[0], "id", "") == "SUCHEN":
                return ast.literal_eval(k.value)


paar = os.environ["EBAY_APP_ID"].strip() + ":" + os.environ["EBAY_CERT_ID"].strip()
token = abruf(
    "https://api.ebay.com/identity/v1/oauth2/token",
    urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "scope": "https://api.ebay.com/oauth/api_scope",
    }).encode(),
    {"Authorization": "Basic " + base64.b64encode(paar.encode()).decode(),
     "Content-Type": "application/x-www-form-urlencoded"},
)["access_token"]

gruppen = {}
for name, begriff in lade_suchen().items():
    gruppe = gruppen.setdefault(name.replace("Knockout", "Knock Out"), {})
    for start in range(0, 1000, 200):
        werte = urllib.parse.urlencode({
            "q": begriff, "sort": "newlyListed", "limit": 200, "offset": start,
            "filter": "buyingOptions:{FIXED_PRICE|AUCTION}",
        })
        antwort = abruf(
            "https://api.ebay.com/buy/browse/v1/item_summary/search?" + werte,
            kopf={"
