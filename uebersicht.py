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
            kopf={"Authorization": "Bearer " + token,
                  "X-EBAY-C-MARKETPLACE-ID": "EBAY_DE"},
        )
        for a in antwort.get("itemSummaries", []):
            gruppe[a["itemId"]] = a
        if start + 200 >= antwort.get("total", 0):
            break

jetzt = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M")
seite = [
    "<!doctype html><meta charset='utf-8'><meta name='robots' content='noindex'>",
    "<meta name='viewport' content='width=device-width, initial-scale=1'>",
    "<title>Meine Angebote</title>",
    "<style>body{font-family:sans-serif;margin:16px;color-scheme:light dark}"
    "summary{font-size:18px;font-weight:bold;padding:10px 0}li{margin:0 0 12px}</style>",
    f"<h1>Meine Angebote</h1><p>Stand: {jetzt}</p>",
]
for name, angebote in gruppen.items():
    seite.append(f"<details><summary>{html.escape(name)}: {len(angebote)} verfügbar</summary><ol>")
    for a in angebote.values():
        preis = a.get("price") or a.get("currentBidPrice") or {}
        art = "Auktion" if "AUCTION" in a.get("buyingOptions", []) else "Sofort-Kauf"
        seite.append(
            f"<li><a href='{html.escape(a.get('itemWebUrl', ''))}'>{html.escape(a['title'])}</a>"
            f"<br>{preis.get('value', '?')} {preis.get('currency', '')} · {art}</li>"
        )
    seite.append("</ol></details>")

os.makedirs("_site", exist_ok=True)
with open("_site/index.html", "w", encoding="utf-8") as f:
    f.write("\n".join(seite))
