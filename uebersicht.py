import ast, base64, html, json, os, re, shutil, time
import urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import guenstig
import markt
import neuheiten
import tippfehler as tipp
from vergleich import vergleiche
import fotosuche
import gemeinsam
from gemeinsam import (AMAZON, TIPP_ALLGEMEIN, TIPP_NAME, TIPP_WORTE, berichtigt, cm_produkt,
                       ist_deal, ist_neu, mit_auswahl, namen_liste, tippfehler)


def abruf(url, daten=None, kopf=None):
    anfrage = urllib.request.Request(url, data=daten, headers=kopf or {})
    for versuch in (1, 2, 3):  # kurze Aussetzer von eBay überbrücken
        try:
            with urllib.request.urlopen(anfrage, timeout=30) as antwort:
                return json.load(antwort)
        except OSError as fehler:
            code = getattr(fehler, "code", 500)
            if versuch == 3 or (code < 500 and code != 429):
                raise
            time.sleep(5 * versuch)


def lade_wert(name, sonst=None):
    with open("melder.py", encoding="utf-8") as f:
        for k in ast.parse(f.read()).body:
            if isinstance(k, ast.Assign):
                if getattr(k.targets[0], "id", "") == name:
                    return ast.literal_eval(k.value)
    return sonst


SUCHEN = lade_wert("SUCHEN", {})
AUSBLENDEN = lade_wert("AUSBLENDEN", [])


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
    paar = os.environ["EBAY_APP_ID"].strip()
    paar += ":" + os.environ["EBAY_CERT_ID"].strip()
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


KOPF = {
    "Authorization": "Bearer " + hole_token(),
    "X-EBAY-C-MARKETPLACE-ID": "EBAY_DE",
    # allgemeine Berliner Postleitzahl, damit eBay den Versand berechnet
    "X-EBAY-C-ENDUSERCTX": "contextualLocation=country%3DDE%2Czip%3D10115",
}
BASIS = "https://api.ebay.com/buy/browse/v1/item_summary/search?"


def ebay_rest():
    """(übrige Abfragen, Stunden bis eBay neu zählt), None wenn unbekannt"""
    try:
        antwort = abruf("https://api.ebay.com/developer/analytics/v1_beta/rate_limit/"
                        "?api_name=browse&api_context=buy", kopf=KOPF)
        rate = [r for l in antwort["rateLimits"] for x in l["resources"]
                if x["name"] == "buy.browse" for r in x["rates"]][0]
        ende = datetime.fromisoformat(rate["reset"].replace("Z", "+00:00"))
        stunden = min(24, max(0, (ende - datetime.now(timezone.utc)).total_seconds() / 3600))
        uebrig = int(rate["remaining"])
        # Nach dem Tageswechsel bleibt eBays Zähler manchmal stehen: dann zählt der Wächter mit
        wacht = waechter_roh()
        if wacht.get("geschaetzt") and time.time() - wacht["zeit"] < 1800:
            print("eBay-Zähler hängt bei", uebrig, "- der Wächter rechnet selbst")
            uebrig = int(wacht["uebrig"])
        elif 5000 - uebrig > 400 + (24 - stunden) * 400:
            print("eBay-Zähler hängt bei", uebrig, "- vorsichtig geschätzt")
            uebrig = int(5000 - (24 - stunden) * 200)
        return uebrig, stunden
    except Exception as fehler:  # nur zur Vorsorge, darf nie stören
        print("eBay-Limit unbekannt:", repr(fehler)[:100])
        return None


def waechter_an():
    """Ist die Adresse des Wächters bei Cloudflare als Geheimnis WAECHTER_URL hinterlegt?"""
    return bool(os.environ.get("WAECHTER_URL", "").strip())


def waechter_roh():
    """stand.json des Wächters oder {}. Die Adresse selbst bleibt geheim, sie steht nie auf der Seite."""
    adresse = os.environ.get("WAECHTER_URL", "").strip().rstrip("/")
    try:
        return abruf(("" if "://" in adresse else "https://") + adresse + f"/stand.json?t={int(time.time())}",
                     kopf={"User-Agent": "DealBaer/1.0"}) if adresse else {}
    except Exception as fehler:
        print("Wächter nicht erreichbar:", type(fehler).__name__)
        return {}


def waechter_stand():
    """Lebenszeichen des Wächters für 'Läuft alles?': {'w': Zeit, 'wt': Minuten} oder {}"""
    if not waechter_an():
        return {}
    a = waechter_roh()
    return {"w": int(a.get("zeit") or 0), "wt": int(a.get("takt") or 0)}


def tempo(rest, suchen):
    """Minuten bis zur nächsten Preissuche. 0 = keine, dann haben die Pushs Vorrang.
    Der Melder braucht je Stunde etwa 13 Abfragen pro Suche, dazu Wecker, Tippfehler und Seitenbau."""
    if rest is None:
        return 180 if suchen <= 8 else 0
    uebrig, stunden = rest
    # Mit Wächter: möglichst jede Minute, der Melder nur noch als Reserve
    pushs = 185 if waechter_an() else 13 * suchen + 50
    if uebrig < stunden * pushs + 100:
        return 0
    return 45 if uebrig > stunden * (pushs + 65) + 200 else 165


REST = ebay_rest()
TEMPO = tempo(REST, len(lade_produkte()))
if os.environ.get("FRISCH") == "true" and TEMPO:  # von Hand gestartet: sofort neu suchen
    TEMPO = 1
if REST:
    print(f"eBay-Abfragen übrig: {REST[0]}, neue Zählung in {REST[1]:.1f} Std, Preise alle {TEMPO} Min")

gruppen = {}
cardmarket = {}
for name, begriff, link in lade_produkte():
    name = name.replace("Knockout", "Knock Out")
    if link or name not in cardmarket:
        cardmarket[name] = link
    gruppe = gruppen.setdefault(name, {})
    for start in range(0, 1000, 200):
        werte = urllib.parse.urlencode({
            "q": begriff, "sort": "newlyListed", "limit": 200, "offset": start,
            "filter": "buyingOptions:{FIXED_PRICE|AUCTION}",
        })
        antwort = abruf(BASIS + werte, kopf=KOPF)
        for a in antwort.get("itemSummaries", []):
            gruppe[a["itemId"]] = a
        if start + 200 >= antwort.get("total", 0):
            break

neue = [n for n in gruppen if n not in SUCHEN]
gruppen = {n: gruppen[n] for n in neue[::-1] + [n for n in gruppen if n in SUCHEN]}

# --- Tippfehler-Suche ---
auftraege = [(n.replace("Knockout", "Knock Out"), *tippfehler(b)) for n, b, _ in lade_produkte()]
auftraege.append((TIPP_NAME, TIPP_ALLGEMEIN, TIPP_WORTE))
schon_da = {i for g in gruppen.values() for i in g}
for name, begriff, worte in auftraege:
    if not begriff:
        continue
    werte = urllib.parse.urlencode({"q": begriff, "sort": "newlyListed", "limit": 200,
                                    "filter": "buyingOptions:{FIXED_PRICE|AUCTION}"})
    try:
        treffer = abruf(BASIS + werte, kopf=KOPF).get("itemSummaries", [])
    except OSError as fehler:
        print("Tippfehler-Suche übersprungen:", fehler)
        continue
    for a in treffer:
        if not berichtigt(a["title"], worte):
            continue
        a["_fehler"] = tipp.fehler(a["title"], worte)
        a["_richtig"] = tipp.verbessert(a["title"], a["_fehler"])
        if a["_richtig"] and a["itemId"] not in schon_da:
            schon_da.add(a["itemId"])
            gruppen.setdefault(name, {})[a["itemId"]] = a


def tipp_pakete():
    """Allgemeine Tippfehler-Suchen: je Bau ein paar neue, der Rest kommt vom letzten Mal.
    eBay erlaubt höchstens 6 Stunden alte Angebote, hier gelten 5."""
    jetzt, pakete = int(time.time()), dict(tipp.pakete())
    try:
        alt = abruf(f"https://mertkanbln.github.io/ebay-melder/tipp.json?t={jetzt}")
        alt = {b: x for b, x in alt.items() if b in pakete and jetzt - x["zeit"] < 5 * 3600}
    except Exception:
        alt = {}
    faellig = sorted((b for b in pakete if b not in alt or jetzt - alt[b]["zeit"] > 2.5 * 3600),
                     key=lambda b: alt[b]["zeit"] if b in alt else 0)
    for b in faellig[:5] if TEMPO else []:
        try:
            l = abruf(BASIS + urllib.parse.urlencode({
                "q": b, "sort": "newlyListed", "limit": 200,
                "filter": "buyingOptions:{FIXED_PRICE|AUCTION}"}), kopf=KOPF).get("itemSummaries", [])
        except OSError as fehler:
            print("Tippfehler-Paket übersprungen:", fehler)
            continue
        alt[b] = {"zeit": jetzt, "l": [a for a in l if berichtigt(a["title"], pakete[b])
                                       and tipp.VERSIEGELT.search(berichtigt(a["title"], pakete[b]))]}
    os.makedirs("_site", exist_ok=True)
    with open("_site/tipp.json", "w", encoding="utf-8") as f:
        json.dump(alt, f, ensure_ascii=False, separators=(",", ":"))
    zahl = 0
    for b, x in alt.items():
        for a in x["l"]:
            ende = a.get("itemEndDate")
            if a["itemId"] in schon_da or (ende and ende < time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())):
                continue
            a["_fehler"] = tipp.fehler(a["title"], pakete[b])
            a["_richtig"] = tipp.verbessert(a["title"], a["_fehler"])
            schon_da.add(a["itemId"])
            gruppen.setdefault(TIPP_NAME, {})[a["itemId"]] = a
            zahl += 1
    print("Tippfehler-Pakete:", len(alt), "von", len(pakete), "geladen,", zahl, "Angebote")


try:
    tipp_pakete()
except Exception as fehler:  # darf die Seite nie aufhalten
    print("Tippfehler-Pakete übersprungen:", repr(fehler)[:120])

AEHNLICH = {}  # Produkt: Angebote, bei denen nur das Foto passt


def bilder_suchen():
    """Bildersuche zu jedem Produkt. Der letzte Fund bleibt höchstens 5 Stunden (eBay erlaubt 6)."""
    jetzt, arbeit = int(time.time()), {}
    for name, begriff, link in lade_produkte():
        x = arbeit.setdefault(name.replace("Knockout", "Knock Out"), [[], ""])
        x[0].append(begriff)
        x[1] = x[1] or link.rsplit("/", 1)[-1].replace("-", " ")
    try:
        alt = abruf(f"https://mertkanbln.github.io/ebay-melder/foto.json?t={jetzt}")
        alt = {n: x for n, x in alt.items() if n in arbeit and x["b"] == arbeit[n][0] and jetzt - x["zeit"] < 5 * 3600}
    except Exception:
        alt = {}
    leer = lambda t: any(re.search(m, t, re.IGNORECASE) for m in AUSBLENDEN)
    for name, (begriffe, namen) in arbeit.items():
        foto = fotosuche.vorlage(list(gruppen.get(name, {}).values()), leer, jetzt // 3600)
        if foto and TEMPO and (name not in alt or jetzt - alt[name]["zeit"] > 3000):
            try:
                sicher, aehnlich = fotosuche.sortiere(fotosuche.suche(foto, KOPF), begriffe, leer, (), namen)
                # Sichere Funde sammeln sich über mehrere Fotos, ähnliche kommen immer frisch
                merk = {a["itemId"]: a for a in alt.get(name, {}).get("s", []) if jetzt - a["_zeit"] < 5 * 3600}
                merk.update({a["itemId"]: {**a, "_zeit": jetzt} for a in sicher})
                alt[name] = {"zeit": jetzt, "b": begriffe, "s": list(merk.values()), "l": aehnlich}
            except (OSError, ValueError) as fehler:
                print("Bildersuche übersprungen:", repr(fehler)[:100])
    os.makedirs("_site", exist_ok=True)
    with open("_site/foto.json", "w", encoding="utf-8") as f:
        json.dump(alt, f, ensure_ascii=False, separators=(",", ":"))
    vorbei = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
    zahl = 0
    for name, x in alt.items():
        for liste, ziel in ((x["s"], gruppen.setdefault(name, {})), (x["l"], AEHNLICH.setdefault(name, {}))):
            for a in liste:
                if a["itemId"] in schon_da or a.get("itemEndDate") and a["itemEndDate"] < vorbei:
                    continue
                schon_da.add(a["itemId"])
                ziel[a["itemId"]] = a
                zahl += ziel is not AEHNLICH.get(name)
    print("Bildersuche:", len(alt), "Produkte,", zahl, "zusätzliche Angebote,",
          sum(map(len, AEHNLICH.values())), "ähnliche Fotos")


if fotosuche.an():
    try:
        bilder_suchen()
    except Exception as fehler:  # darf die Seite nie aufhalten
        print("Bildersuche übersprungen:", repr(fehler)[:120])

# --- Nicht mehr online: gespeichert werden nur Artikelnummer, Produkt, Datum ---
SEITE = "https://mertkanbln.github.io/ebay-melder/"
ARTIKEL = "https://api.ebay.com/buy/browse/v1/item/"
MAX_PRUEFEN = 20  # schont das Tageslimit von eBay
TAGE = 90


def lade_stand():
    try:
        return abruf(f"{SEITE}stand.json?t={int(time.time())}")
    except urllib.error.HTTPError as fehler:
        if fehler.code == 404:  # allererster Lauf
            return {"online": {}, "weg": {}}
        raise  # sonst abbrechen, damit nichts verloren geht


def ist_weg(artikel_id):
    try:
        a = abruf(ARTIKEL + urllib.parse.quote(artikel_id, safe=""), kopf=KOPF)
    except urllib.error.HTTPError as fehler:
        return fehler.code == 404
    except OSError:
        return False
    ende = a.get("itemEndDate")
    if not ende:
        return False
    ende = datetime.fromisoformat(ende.replace("Z", "+00:00"))
    return ende < datetime.now(timezone.utc)


def nummer(artikel_id):
    teile = artikel_id.split("|")
    return teile[1] if len(teile) > 1 else artikel_id


stand = lade_stand()
heute = datetime.now(ZoneInfo("Europe/Berlin")).date()
aktuell = {}
for name, angebote in gruppen.items():
    for artikel_id in angebote:
        if angebote[artikel_id].get("_bild"):
            continue  # per Bild gefunden: kommt und geht je nach Foto, das ist kein Verkauf
        aktuell.setdefault(nummer(artikel_id), [artikel_id, name])

weg = {n: w for n, w in stand["weg"].items() if n not in aktuell}
fehlend = [(n, w) for n, w in stand["online"].items()
           if n not in aktuell and w[1] in gruppen]
spaeter = fehlend[MAX_PRUEFEN:]
noch_da = []
for n, (artikel_id, name) in fehlend[:MAX_PRUEFEN]:
    if ist_weg(artikel_id):
        weg[n] = [name, heute.isoformat()]
    else:
        noch_da.append((n, [artikel_id, name]))

grenze = (heute - timedelta(days=TAGE)).isoformat()
weg = {n: w for n, w in weg.items() if w[1] >= grenze}
stand = {"online": {**dict(spaeter), **dict(noch_da), **aktuell}, "weg": weg,
         "zeit": int(time.time())}

# --- Cardmarket-Preise für die Sammlung (öffentliche Tagesdateien, nur Versiegeltes) ---
CM = "https://downloads.s3.cardmarket.com/productCatalog/"
SPIEGEL = "https://raw.githubusercontent.com/ZyzyThePizi/pokemon-price-data/main/prices/"


def cent(wert):
    return round(wert * 100) if wert else None


def preise_original():
    namen = abruf(CM + "productList/products_nonsingles_6.json")["products"]
    guide = abruf(CM + "priceGuide/price_guide_6.json")
    werte = {w["idProduct"]: w for w in guide["priceGuides"]}
    liste = []
    for p in namen:
        w = werte.get(p["idProduct"], {})
        liste.append([p["idProduct"], p["name"], cent(w.get("trend")), cent(w.get("low")),
                      p["idCategory"], p["idExpansion"]])
    return guide["createdAt"][:10], liste


def preise_spiegel():
    """Dieselben Zahlen als Kopie, falls die Originaldatei nicht erreichbar ist"""
    namen, guide = abruf(SPIEGEL + "products.json"), abruf(SPIEGEL + "latest.json")
    werte = {w[0]: w for w in guide["rows"]}
    liste = [[p[0], p[1], cent(werte.get(p[0], [0] * 3)[2]), cent(werte.get(p[0], [0] * 3)[1]),
              p[3], p[2]]
             for p in namen["rows"] if p[3] != 51]  # 51 = Einzelkarten
    return guide["sourceCreatedAt"][:10], liste


def hole_preise():
    try:
        alt = abruf(f"{SEITE}preise.json?t={int(time.time())}")
        assert len(alt["p"][0]) == 6 and alt["geholt"]
    except Exception:
        alt = None
    if alt and time.time() - alt["geholt"] < 6 * 3600:
        return alt  # höchstens viermal am Tag neu laden
    for quelle in (preise_original, preise_spiegel):
        try:
            tag, liste = quelle()
            liste = [p for p in liste if p[2]]
            if len(liste) > 500:
                return {"stand": tag, "geholt": int(time.time()), "p": liste}
        except Exception as fehler:
            print("Cardmarket-Preise:", quelle.__name__, repr(fehler)[:200])
    return alt


preise = hole_preise()


CM_NAMEN = namen_liste(preise)


def cm_vergleich(a, gesamt, auktion, porto):
    """Zeile für die Karte und Ersparnis in Prozent"""
    if mit_auswahl(a):
        return "", "", "", False
    p = cm_produkt(a.get("_richtig") or a["title"], CM_NAMEN)
    if not p:
        return "", "", "", False
    wert = p[2] / 100
    weniger = wert - gesamt
    if gesamt / wert > 4 or not auktion and gesamt / wert < 0.4:
        return "", "", "", False  # passt nicht zusammen, vermutlich etwas anderes
    zeile = f"<div class='cv'>Cardmarket {in_euro(wert)}"
    if porto is None:
        return zeile + "</div>", "", in_euro(wert), False
    if auktion:
        zusatz = (f"<b class='mi'>{in_euro(weniger)} darunter</b>" if weniger > 0
                  else "<b>schon darüber</b>")
    elif abs(weniger) < wert * 0.03:
        zusatz = "<b>etwa gleich</b>"
    elif weniger > 0:
        zusatz = f"<b class='gu'>{in_euro(weniger)} günstiger</b>"
    else:
        zusatz = f"<b>{in_euro(-weniger)} teurer</b>"
    deal = not auktion and ist_neu(a) and ist_deal(gesamt, wert)
    return (zeile + zusatz + "</div>", "" if auktion else f"{weniger / wert:.3f}", in_euro(wert),
            deal)


CSS = """
:root{color-scheme:dark}
body{margin:0;padding:16px;background:#0e1117;color:#eef;
font-family:-apple-system,sans-serif}
.tabs{display:grid;grid-template-columns:1fr 1fr;gap:4px;padding:4px;
margin-bottom:16px;border-radius:16px;background:#171b25}
.tabs a{display:flex;align-items:center;justify-content:center;min-height:46px;
border-radius:12px;color:#c9d0e0;font-size:17px;font-weight:600;
text-decoration:none}
.tabs a.an{background:#ffcb05;color:#111;font-weight:800}
h1{margin:0;font-size:28px}
.marke{display:flex;align-items:center;gap:12px;margin-bottom:14px}
.marke img{width:58px;height:58px;border-radius:14px;flex:none;box-shadow:0 0 0 1px #39425a}
.marke .stand{margin:2px 0 0}
.stand{color:#8b93a7;margin:4px 0 14px;display:flex;align-items:center;
justify-content:space-between;gap:8px}
.stand a{color:#ffcb05;border:1px solid #ffcb05;border-radius:99px;
padding:9px 14px;font-size:14px;font-weight:700;text-decoration:none;
white-space:nowrap}
.stand.kn2{margin-top:-4px}
.kn2 a,.kn2 button{flex:1;text-align:center;box-sizing:border-box;min-height:44px;padding:0 6px;
display:flex;align-items:center;justify-content:center;white-space:nowrap;
border:1px solid #ffcb05;background:none;color:#ffcb05;font-size:14px;
font-weight:700;font-family:inherit;line-height:1.2}
.kn2 button.an{background:#ffcb05;color:#111}
.kn2 button:disabled{opacity:.6}
#nm{background:#1f2533;border-radius:12px;padding:10px 14px;margin-bottom:10px;
font-size:14px;line-height:1.4}
.uz{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:8px}
.uz label{color:#c9d0e0;font-size:16px}
#bb input{display:block;width:100%;box-sizing:border-box;margin:8px 0 0}
.alarm{background:#5a1d1d;color:#fff;border-radius:12px;padding:12px 14px;
margin-bottom:10px;font-size:15px}
.cm{display:flex;gap:8px;margin:-4px 0 12px}
.cm a{flex:1;display:flex;align-items:center;justify-content:center;
min-height:44px;border-radius:12px;background:#1c3f9e;color:#fff;
font-size:15px;font-weight:600;text-decoration:none}
.bl{position:absolute;top:8px;left:8px;z-index:1;display:flex;
flex-direction:column;align-items:flex-start;gap:5px;pointer-events:none}
.neu{background:#2f7bff;color:#fff;font-size:12px;font-weight:800;
padding:5px 9px;border-radius:99px}
.k .x{font-size:13px;font-weight:600;color:#7fd6a8;padding:0;margin-top:8px;
white-space:nowrap}
.k .x.b{color:#ffcb05}
.feuer,.tipp{background:#d8402f;color:#fffffe;font-size:11px;font-weight:800;
padding:5px 8px;border-radius:99px}
.tipp{background:#6b4fd0}
.tipp.klein{background:#56678a}
.tipp.foto{background:#1f7a6d}
.af{margin:14px 0 4px;border:1px solid #2a3040;border-radius:14px;background:#171b25;padding:0 12px}
.af summary{display:flex;align-items:center;gap:10px;min-height:54px;font-size:16px;font-weight:700;cursor:pointer;list-style:none}
.af summary::-webkit-details-marker{display:none}
.af summary svg{flex:none;color:#ffcb05}
.af summary b{margin-left:auto;color:#ffcb05}
.af summary::after{content:'';width:9px;height:9px;margin:-4px 4px 0 6px;border:solid #8b93a7;border-width:0 2px 2px 0;transform:rotate(45deg)}
.af[open] summary::after{transform:rotate(225deg);margin-top:4px}
.af p{margin:0 0 12px;color:#a2abc0;font-size:14px;line-height:1.4}
.af .gitter{padding-bottom:12px}
.k a .fe{margin:8px 0 2px;padding:7px 9px;border-left:3px solid #56678a;border-radius:9px;background:#0e1117;font-size:13px;line-height:1.5;overflow-wrap:anywhere;color:#a2abc0}
.k a .fe.gross{border-color:#8f6bff}
.fe s{color:#ff8a80}
.fe b{color:#7fd6a8}
.fw{display:flex;gap:7px;overflow-x:auto;margin:0 0 12px;scrollbar-width:none}
.fw button{flex:none;min-height:42px;padding:0 13px;border:1px solid #2a3040;border-radius:99px;background:#171b25;color:#c9d0e0;font-size:14px;font-weight:600}
.fw button[aria-pressed=true]{border-color:#ffcb05;background:#ffcb05;color:#111;font-weight:800}
.best{background:#ffcb05;color:#111;
font-size:11px;font-weight:800;padding:5px 8px;border-radius:99px}
input,select{width:100%;box-sizing:border-box;padding:12px;margin-bottom:8px;
border-radius:12px;border:1px solid #2a3040;background:#171b25;color:#eef;
font-size:16px}
.reihe{display:flex;gap:8px;overflow-x:auto;margin:0 -16px 10px 0;padding-right:16px;scrollbar-width:none}
.reihe::-webkit-scrollbar{display:none}
.fz{display:flex;gap:8px;margin-bottom:10px}
.fz .in{flex:1;min-width:0;display:flex;align-items:center;padding-left:14px;border:1px solid #2a3040;border-radius:14px;background:#171b25;color:#8b93a7}
.fz .in:focus-within{border-color:#ffcb05}
.fz .in svg{flex:none}
.fz input{flex:1;min-width:0;min-height:50px;margin:0;padding:0 12px 0 9px;border:0;outline:0;background:none;-webkit-appearance:none;appearance:none}
#fb{position:relative;flex:none;display:flex;align-items:center;gap:8px;min-height:50px;padding:0 15px;border-radius:14px;font-size:15px;font-weight:700}
#fb svg{color:#ffcb05}
#fb i{position:absolute;top:-7px;right:-6px;display:grid;place-items:center;min-width:22px;height:22px;border-radius:99px;background:#ffcb05;color:#111;font-size:12px;font-style:normal;font-weight:800}
#fa{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:12px}
#fa button{min-height:38px;padding:0 12px;border:1px solid #ffcb05;border-radius:10px;background:none;color:#ffcb05;font-weight:700}
#fo{position:fixed;inset:0;z-index:8;background:rgba(0,0,0,.6)}
#fs{position:fixed;left:0;right:0;bottom:0;z-index:9;box-sizing:border-box;max-width:520px;max-height:92vh;margin:0 auto;padding:18px 16px calc(16px + env(safe-area-inset-bottom));overflow-y:auto;border-top:1px solid #2a3040;border-radius:22px 22px 0 0;background:#171b25}
.fk{display:flex;align-items:center;justify-content:space-between}
.fk h3{margin:0;font-size:24px}
#zr{min-height:44px;padding:0 4px;border:0;background:none;color:#ffcb05;font-size:15px;font-weight:700}
#zr:disabled{color:#8b93a7}
#fs h4{margin:15px 0 8px;color:#c9d0e0;font-size:15px;font-weight:600}
.fg{display:flex;flex-wrap:wrap;gap:7px}
.fg button{min-height:44px;padding:0 14px;border:0;border-radius:12px;background:#1f2533;color:#c9d0e0;font-size:15px;font-weight:600}
.fg button[aria-pressed=true]{background:#ffcb05;color:#111;font-weight:800}
#fs .zwei input{min-height:50px;border:0;background:#1f2533}
#fl{width:100%;min-height:54px;margin-top:18px;border:0;border-radius:14px;background:#ffcb05;color:#111;font-size:17px;font-weight:800}
button{white-space:nowrap;padding:9px 14px;border-radius:99px;font-size:14px;
border:1px solid #2a3040;background:#171b25;color:#eef}
button.an{background:#ffcb05;color:#111;font-weight:700}
h2{font-size:18px}
h2 b{color:#ffcb05}
.gitter{display:grid;gap:10px;
grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}
.k{display:flex;flex-direction:column;overflow:hidden;background:#171b25;
border:1px solid #2a3040;border-radius:14px}
.k a{color:#eef;text-decoration:none}
.k .w{padding:0 10px 10px;margin-top:auto}
.w:empty{display:none}
.k .d.so{color:#7fd6a8;margin-top:6px}
.k .kn{padding:0 10px 10px;margin-top:auto}
.kn a{display:flex;align-items:center;justify-content:center;min-height:44px;
box-sizing:border-box;margin-top:8px;border:1px solid #3fa676;border-radius:10px;
color:#7fd6a8;font-size:16px;font-weight:700}
.w button{width:100%;min-height:44px;margin-top:8px;border-radius:10px;
white-space:normal;padding:6px}
.w .er{border-color:#ffcb05;background:none;color:#ffcb05;font-weight:700;
font-size:16px}
.w .er.an{background:#ffcb05;color:#111}
.w .er:disabled{border-color:#2a3040;color:#8b93a7;font-weight:400}
#bd{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:8}
#bb{position:fixed;left:0;right:0;bottom:0;z-index:9;background:#171b25;
border-top:1px solid #2a3040;border-radius:20px 20px 0 0;max-width:520px;
margin:0 auto;max-height:85vh;overflow-y:auto;
padding:20px 16px calc(16px + env(safe-area-inset-bottom))}
#bb h3{margin:0;font-size:24px}
#bb p{color:#c9d0e0;font-size:16px;line-height:1.45;margin:8px 0 14px}
#bb #bn{color:#fff;font-size:18px;font-weight:600;line-height:1.35}
#bb a,#bb button,#bb select{display:flex;align-items:center;
justify-content:center;width:100%;box-sizing:border-box;min-height:54px;
margin:8px 0 0;border:1px solid #2a3040;border-radius:12px;background:#1f2533;
color:#fff;font-size:19px;font-weight:600;font-family:inherit;
text-decoration:none}
#bb select{text-align:center;text-align-last:center}
#bb a.da{border-color:#ffcb05;color:#ffcb05}
#bb #bl{background:#ffcb05;color:#111;font-weight:700}
#bb #bo{color:#ff8a80}
#bb #bx{background:none;border:0;color:#c9d0e0}
.w p{font-size:12px;line-height:1.4;color:#8b93a7;margin:8px 0 0}
.k img{width:100%;aspect-ratio:1;object-fit:contain;background:#fff}
.k div{padding:10px}
.k div div{padding:0}
.t{font-size:13px;line-height:1.35;height:4em;overflow:hidden}
.p{font-size:18px;font-weight:700;margin:6px 0}
.zwei{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:8px}
.zwei input,.zwei select{margin:0;min-width:0}
#leer{color:#c9d0e0;text-align:center;padding:22px 0 30px}
#lz{min-height:46px;border-color:#ffcb05;color:#ffcb05;font-weight:700}
.k{position:relative}
.hz{position:absolute;top:8px;right:8px;width:42px;height:42px;padding:0;
background:rgba(14,17,23,.8);font-size:20px;line-height:1}
.mix .k[data-a='auktion']{border-color:#c8651f}
.k .v{font-size:12px;line-height:1.45;color:#c9d0e0;padding:0;margin:-2px 0 8px}
.k .v b{color:#fff;font-size:14px}
.k .cv{margin:0 0 8px;padding:7px 8px;border-radius:9px;background:#0e1117;color:#a2abc0;font-size:12px;line-height:1.35}
.cv b{display:block;margin-top:1px;color:#c9d0e0;font-size:13px}
.cv .gu{color:#7fd6a8}
.cv .mi{color:#ffcb05}
.z .c{color:#a2abc0;font-size:12px;margin-top:2px}
.k em{color:#ffb74d;font-style:normal}
.a{font-size:11px;padding:3px 8px;border-radius:99px;background:#1f6f4a}
.a.auktion{background:#a34a12}
.k .a{color:#fff}
.k .d{color:#8b93a7;font-size:12px;line-height:1.4;padding:0;margin-top:10px}
.k .d.e{color:#ffcb05;margin-top:6px}
.weg{background:#171b25;border:1px solid #2a3040;border-radius:14px;
padding:12px 14px;margin:8px 0}
.weg summary{font-weight:700;font-size:16px}
.weg summary b{color:#ffcb05}
.weg p{color:#8b93a7;font-size:13px}
.weg h3{font-size:14px;margin:14px 0 4px}
.weg a{display:flex;justify-content:space-between;padding:10px 0;color:#9ecbff;
text-decoration:none;border-top:1px solid #2a3040;font-size:14px}
.weg a span{color:#8b93a7}
.sp{flex:1.25;display:flex;border:1px solid #ffcb05;border-radius:99px;overflow:hidden}
.stand .sp button{border:0;border-radius:0;gap:7px}
.stand .sp #nz{flex:0 0 44px;border-left:1px solid #ffcb05;font-size:15px}
.stand .sp.an button{background:#ffcb05;color:#111}
.stand .sp.an #nz{border-left-color:rgba(0,0,0,.25)}
.hin{margin:-6px 0 12px;color:#a2abc0;font-size:14px;line-height:1.4}
#eb{margin:0 0 14px}
.ek{display:flex;align-items:baseline;justify-content:space-between;gap:8px;margin:0 0 8px}
.ek h2{margin:0;font-size:18px}
.ek span{color:#8b93a7;font-size:12px}
.el{background:#171b25;border:1px solid #2a3040;border-radius:16px;overflow:hidden}
.z{display:flex;align-items:center;border-top:1px solid #2a3040;padding-right:4px}
.z:first-child{border-top:0}
.z a{flex:1;min-width:0;display:flex;align-items:center;gap:12px;padding:10px 0 10px 12px;color:#eef;text-decoration:none}
.z img{width:58px;height:58px;border-radius:10px;object-fit:contain;background:#fff;flex:none}
.z .m{flex:1;min-width:0}
.z .r{color:#ffcb05;font-size:15px;font-weight:800}
.z.eil .r{color:#ff8a80}
.z .n{font-size:14px;margin:2px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.z .g{font-size:16px;font-weight:800}
.z .g small{color:#8b93a7;font-size:12px;font-weight:400;margin-left:7px}
.z button{flex:none;width:46px;height:46px;margin:0 4px;padding:0;border:0;border-radius:50%;background:none;color:#ffcb05;display:grid;place-items:center}
.z button.an{background:#ffcb05;color:#111}
.z button:disabled{color:#566}
#eb .me{width:100%;min-height:46px;border:0;border-top:1px solid #2a3040;border-radius:0;background:none;color:#ffcb05;font-weight:700}
#bb h4{margin:20px 0 4px;font-size:17px}
#bb .tip{margin:8px 0 2px;font-size:14px;color:#a2abc0}
#bb #pn{min-height:54px;margin-top:14px;background:#1f2533;font-size:18px}
#bb #ps{background:#ffcb05;color:#111;font-weight:800}
#bb #pm{margin:12px 0 0;padding:10px 14px;border-radius:12px;background:#1f2533;font-size:15px}
#bb #px{border:0;background:none;color:#c9d0e0}
.pz{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:12px 0;border-top:1px solid #2a3040}
.pz .sg{flex:0 0 100%;box-sizing:border-box;display:grid;grid-template-columns:1fr 1.25fr 1fr;gap:3px;padding:3px;border-radius:12px;background:#1f2533}
#bb .pz .sg button{min-width:0;min-height:42px;padding:0;border:0;border-radius:9px;background:none;color:#c9d0e0;font-size:14px;font-weight:600}
#bb .pz .sg button[aria-pressed=true]{background:#ffcb05;color:#111;font-weight:800}
.pz:first-child{border-top:0}
.wp{flex:0 0 100%;display:flex;align-items:center;gap:10px;font-size:15px;color:#c9d0e0}
.wp span{flex:1;min-width:0}
.pz .wp small{color:#8b93a7}
#bb .wp label{display:flex;flex:none;align-items:center;gap:6px;box-sizing:border-box;width:auto;min-height:44px;margin:0;padding:0 12px;border-radius:12px;background:#1f2533;color:#8b93a7;font-size:15px}
#bb .wp input{all:unset;width:64px;line-height:44px;text-align:right;font-size:17px;font-weight:700;color:#fff}
#bb .wp input::placeholder{color:#8b93a7;font-weight:400}
#bb .wp.ein label,#bb .wp label:focus-within{box-shadow:inset 0 0 0 2px #ffcb05;color:#fff}
.pz>div:first-child{flex:1;min-width:0;font-size:16px;font-weight:600;line-height:1.3;overflow-wrap:anywhere}
.pz small{display:block;margin-top:2px;color:#7fd6a8;font-size:13px;font-weight:400}
.pz.zz>div:first-child{color:#8b93a7}
.pz.zz small{color:#ffb74d}
#bb .pz button{flex:none;width:auto;min-width:46px;min-height:46px;margin:0;padding:0 10px;font-size:15px;color:#ffcb05}
#bb .pz .rot{color:#ff8a80}
#bb button:disabled{opacity:.5}
[hidden]{display:none!important}
"""

JS = """
const q=document.getElementById('q');
const s={value:'neu'}; // Sortierung
const wahl={sp:'',la:''};  // Sprache und Land
var gebaut;
let g='alle', art='alle', fehlerWahl='';
const el=id=>document.getElementById(id);
let herz=[];
try{herz=JSON.parse(localStorage.getItem('herz')||'[]')}catch(e){}
const zahl=x=>{const n=parseFloat(x.value.replace(',','.'));return isNaN(n)?null:n;};
function passt(k){
  const d=k.dataset, von=zahl(el('pv')), bis=zahl(el('pb'));
  if((d.u=='1')!=(art=='aus')&&!(art=='herz'&&herz.includes(d.id))) return false;
  if(art=='herz'&&!herz.includes(d.id)) return false;
  if((art=='sofort'||art=='auktion')&&d.a!=art) return false;
  if(s.value=='bald'&&(!d.e||Date.parse(d.e)<Date.now())) return false;
  if(fehlerWahl&&d.f&&d.f!=fehlerWahl&&k.parentNode.previousElementSibling&&k.parentNode.previousElementSibling.id=='fw') return false;
  if(wahl.sp&&!d.s.split(' ').includes(wahl.sp)) return false;
  if(wahl.la&&!wahl.la.split(' ').includes(d.l)) return false;
  if(von!==null&&+d.p<von||bis!==null&&+d.p>bis) return false;
  return d.t.includes(q.value.toLowerCase().trim());
}
function zeigen(){
  let alle=0;
  document.body.classList.toggle('mix',art=='alle');
  document.querySelectorAll('section').forEach(sec=>{
    let n=0;
    sec.querySelectorAll('.k').forEach(k=>{
      k.hidden=!passt(k);
      if(!k.hidden&&!k.closest('.af')) n++;
    });
    const af=sec.querySelector('.af');  // "Ähnliche Fotos" zählen getrennt
    if(af){const z=af.querySelectorAll('.k:not([hidden])').length;af.hidden=!z;af.querySelector('b').textContent=z;}
    sec.querySelector('h2 b').textContent=n;
    sec.hidden = !n&&!(af&&!af.hidden) || g!='alle' && sec.dataset.g!=g;
    if(!sec.hidden) alle+=n;
  });
  el('leer').hidden=alle>0;
  filterZeigen(alle);
  if(typeof gebaut!='undefined') bald();
}
function sortieren(){
  document.querySelectorAll('.gitter').forEach(box=>{
    const tipps=box.previousElementSibling&&box.previousElementSibling.id=='fw';  // große Fehler zuerst
    [...box.children].sort((x,y)=>{
      if(s.value=='neu') return (tipps?(y.dataset.f=='gross')-(x.dataset.f=='gross'):0)||y.dataset.d.localeCompare(x.dataset.d);
      if(s.value=='bald') return (x.dataset.e||'9').localeCompare(y.dataset.e||'9');
      if(s.value=='cm') return (y.dataset.c||-9)-(x.dataset.c||-9);
      if(s.value=='billig') return x.dataset.p-y.dataset.p;
      return y.dataset.p-x.dataset.p;
    }).forEach(k=>box.appendChild(k));
  });
}
if(document.getElementById('fw')) document.getElementById('fw').onclick=e=>{
  const v=e.target.dataset.v;
  if(v===undefined) return;
  fehlerWahl=v;
  document.querySelectorAll('#fw button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.v==v));
  zeigen();
};
function herzen(){
  document.querySelectorAll('.hz').forEach(b=>{
    const id=b.parentNode.dataset.id, da=herz.includes(id);
    b.textContent=da?'❤️':'♡';
    b.onclick=()=>{
      herz=herz.includes(id)?herz.filter(x=>x!=id):herz.concat(id);
      try{localStorage.setItem('herz',JSON.stringify(herz))}catch(e){}
      herzen(); zeigen();
    };
  });
}
// Filter: Knöpfe im Fenster, aktive Filter stehen als Schilder unter der Suche
const GRUND={s:'neu',art:'alle',sp:'',la:''};
const stand=f=>f=='s'?s.value:f=='art'?art:wahl[f];
function setzen(f,v){
  if(f=='s'){s.value=v;sortieren();}
  else if(f=='art') art=v;
  else if(f=='preis') el('pv').value=el('pb').value='';
  else wahl[f]=v;
  zeigen();
}
const knopfVon=(f,v)=>[...document.querySelectorAll(".fg[data-f='"+f+"'] button")].find(b=>b.dataset.v==v);
const aktiveFilter=()=>Object.keys(GRUND).filter(f=>stand(f)!=GRUND[f])
  .concat(zahl(el('pv'))!==null||zahl(el('pb'))!==null?['preis']:[]);
function gefiltert(){return !!(q.value.trim()||g!='alle'||aktiveFilter().length);}
function filterZeigen(alle){
  const l=aktiveFilter();
  document.querySelectorAll('.fg button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.v==stand(b.parentNode.dataset.f)));
  el('fn').hidden=!l.length;el('fn').textContent=l.length;
  el('fb').setAttribute('aria-label',l.length?'Filter, '+l.length+' aktiv':'Filter');
  el('zr').disabled=!l.length;
  el('fl').textContent=alle==1?'1 Angebot anzeigen':alle+' Angebote anzeigen';
  el('fa').hidden=!l.length;
  el('fa').replaceChildren(...l.map(f=>{
    const b=document.createElement('button'), von=zahl(el('pv')), bis=zahl(el('pb'));
    const text=f!='preis'?knopfVon(f,stand(f)).textContent:von===null?'bis '+bis+' €':bis===null?'ab '+von+' €':von+' bis '+bis+' €';
    b.type='button';b.textContent=text+' ✕';b.setAttribute('aria-label',text+' entfernen');
    b.onclick=()=>setzen(f,GRUND[f]);
    return b;
  }));
}
function filterAuf(auf){
  el('fo').hidden=el('fs').hidden=!auf;
  document.body.style.overflow=auf?'hidden':'';
  if(auf) el('fs').scrollTop=0;
}
document.querySelectorAll('.fg button').forEach(b=>b.onclick=()=>setzen(b.parentNode.dataset.f,b.dataset.v));
el('fb').onclick=()=>filterAuf(true);
el('fo').onclick=el('fl').onclick=()=>filterAuf(false);
['pv','pb'].forEach(i=>{
  el(i).oninput=zeigen;
  el(i).onkeydown=e=>{if(e.key=='Enter') el(i).blur();};
});
const produktKnoepfe=[...document.querySelectorAll('.reihe button')];
function produkt(b){
  produktKnoepfe.forEach(x=>x.classList.toggle('an',x==b));
  g=b.dataset.g;
  zeigen();
}
produktKnoepfe.forEach(b=>b.onclick=()=>produkt(b));
el('zr').onclick=()=>{
  s.value='neu';art='alle';wahl.sp=wahl.la='';el('pv').value=el('pb').value='';
  sortieren();zeigen();
};
el('lz').onclick=()=>{q.value='';el('zr').onclick();produkt(produktKnoepfe[0]);};
q.oninput=zeigen;
q.onkeydown=e=>{if(e.key=='Enter') q.blur();};
// NEU: alles, was beim letzten Besuch noch nicht da war (Pause ab 30 Minuten)
(()=>{
  const ids=[...document.querySelectorAll('.k')].map(k=>k.dataset.id);
  let b=null;
  try{b=JSON.parse(localStorage.getItem('besuch'))}catch(e){}
  if(!b||!Array.isArray(b.alt)) b={alt:ids,jetzt:ids};
  else if(Date.now()-b.zeit>1800000) b.alt=[...new Set(b.alt.concat(b.jetzt))].slice(-4000);
  const alt=new Set(b.alt);
  document.querySelectorAll('.k').forEach(k=>{
    if(k.closest('.af')||alt.has(k.dataset.id)) return;
    const n=document.createElement('span');
    n.className='neu'; n.textContent='NEU';
    k.querySelector('.bl').prepend(n);
  });
  try{localStorage.setItem('besuch',JSON.stringify(
    {alt:b.alt,jetzt:[...new Set((b.jetzt||[]).concat(ids))].slice(-1500),zeit:Date.now()}))}catch(e){}
})();
herzen();sortieren();zeigen();

// Auktions-Erinnerung über den Kalender des Handys
const $=id=>document.getElementById(id);
let gewaehlt={}, offen=null;
try{gewaehlt=JSON.parse(localStorage.getItem('kalender')||'{}')}catch(e){}
function sichern(){
  try{localStorage.setItem('kalender',JSON.stringify(gewaehlt))}catch(e){}
}
function dauer(m,kurz){
  if(m<=60) return m+(kurz?' Min':' Minuten');
  if(m<1440) return String(m/60).replace('.',',')+(kurz?' Std':' Stunden');
  return m/1440+(m==1440?' Tag':' Tage');
}
function knopf(w){
  const k=w.closest('.k'), da=gewaehlt[k.dataset.id];
  const b=document.createElement('button');
  b.className='er'+(da?' an':'');
  b.textContent=da?'✓ '+dauer(da,1)+' vorher':'⏰ Erinnern';
  const rest=Date.parse(k.dataset.e)-Date.now();
  if(rest<340000){b.textContent=rest<0?'Beendet':'Endet gleich';b.disabled=true;}
  b.onclick=()=>auf(w);
  w.replaceChildren(b);
}
function setze(l,m){
  l.href='kalender/'+offen.closest('.k').dataset.id+'-'+m+'.ics';
  l.onclick=()=>{
    const w=offen;
    gewaehlt[w.closest('.k').dataset.id]=m;
    sichern();
    setTimeout(()=>{knopf(w);zu();},600);
  };
}
function auf(w){
  offen=w;
  const k=w.closest('.k'), da=gewaehlt[k.dataset.id];
  const geht=m=>Date.parse(k.dataset.e)-m*60000>Date.now()+30000;
  $('bn').textContent=k.querySelector('.t').textContent;
  document.querySelectorAll('#bz a').forEach(l=>{
    const m=+l.dataset.m;
    l.hidden=!geht(m);
    l.classList.toggle('da',m==da);
    setze(l,m);
  });
  $('bs').value='';
  [...$('bs').options].forEach(o=>{ if(o.value) o.disabled=!geht(+o.value); });
  $('bl').hidden=true;
  $('bh').hidden=!da;
  $('bo').hidden=!da;
  nur('b1');
  $('bd').hidden=$('bb').hidden=false;
  document.body.style.overflow='hidden';
}
let frischeSeite=0;
const nur=id=>['b1','b2','b3','b4','b5'].forEach(x=>{$(x).hidden=x!=id;});
function zu(){
  if(frischeSeite) ladeNeu(frischeSeite);
  bald();
  $('bd').hidden=$('bb').hidden=true;
  document.body.style.overflow='';
}
$('bs').onchange=()=>{
  const m=+$('bs').value;
  $('bl').hidden=!m;
  if(m){ $('bl').textContent=dauer(m)+' vorher erinnern'; setze($('bl'),m); }
};
$('bo').onclick=()=>{
  delete gewaehlt[offen.closest('.k').dataset.id];
  sichern();
  knopf(offen);
  $('b1').hidden=true;
  $('b2').hidden=false;
};
$('bd').onclick=$('bx').onclick=$('by').onclick=zu;
document.querySelectorAll('.w').forEach(knopf);

// Endet bald: Auktionen der nächsten 24 Stunden, die nächste zuerst
let mehr=false;
function bald(){
  const box=$('eb'), jetzt=Date.now(), schon=new Set();
  const liste=[...document.querySelectorAll("section>.gitter>.k[data-a='auktion']")].filter(k=>{
    const d=k.dataset, rest=Date.parse(d.e)-jetzt;
    if(d.u=='1'||!(rest>0&&rest<=86400000)||schon.has(d.id)) return false;
    schon.add(d.id);
    return true;
  }).sort((x,y)=>Date.parse(x.dataset.e)-Date.parse(y.dataset.e));
  box.hidden=!liste.length||gefiltert();
  if(box.hidden) return;
  const neu=(art,klasse,text)=>{
    const x=document.createElement(art);
    if(klasse) x.className=klasse;
    if(text) x.textContent=text;
    return x;
  };
  const kopf=neu('div','ek'), titel=neu('h2','','⏳ Endet bald · ');
  titel.append(neu('b','',String(liste.length)));
  const uhr=new Date($('nr').dataset.bau*1000).toLocaleTimeString('de-DE',
    {hour:'2-digit',minute:'2-digit',timeZone:'Europe/Berlin'});
  kopf.append(titel,neu('span','','Gebote von '+uhr+' Uhr'));
  const reihe=neu('div','el');
  liste.slice(0,mehr?99:4).forEach(k=>{
    const min=Math.floor((Date.parse(k.dataset.e)-jetzt)/60000), w=k.querySelector('.w');
    const e=neu('div','z'+(min<60?' eil':'')), a=neu('a'), bild=neu('img'), m=neu('div','m');
    a.href=k.querySelector('a').href;
    bild.src=k.querySelector('img').src; bild.alt=''; bild.loading='lazy';
    const g=neu('div','g',k.querySelector('.p').textContent);
    g.append(neu('small','',k.querySelector('.x').textContent.replace(/^🔨 /,'')));
    const cp=k.dataset.cm;
    m.append(neu('div','r',min<1?'Gleich vorbei':min<60?'Noch '+min+' Min'
        :'Noch '+Math.floor(min/60)+' Std '+min%60+' Min'),
      neu('div','n',k.querySelector('.t').textContent),g);
    if(cp) m.append(neu('div','c','Cardmarket '+cp));
    a.append(bild,m);
    const da=gewaehlt[k.dataset.id], b=neu('button',da?'an':'');
    b.innerHTML="<svg viewBox='0 0 24 24' width='22' height='22' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M6 9a6 6 0 0 1 12 0c0 6 2.5 7 2.5 7h-17S6 15 6 9M10 20a2.2 2.2 0 0 0 4 0'/></svg>";
    b.setAttribute('aria-label',da?'Erinnerung '+dauer(da)+' vorher ändern':'Erinnern');
    b.disabled=min<6;
    b.onclick=()=>auf(w);
    e.append(a,b);
    reihe.append(e);
  });
  if(liste.length>4){
    const b=neu('button','me',mehr?'Weniger anzeigen':'Alle '+liste.length+' anzeigen');
    b.onclick=()=>{mehr=!mehr;bald();};
    reihe.append(b);
  }
  box.replaceChildren(kopf,reihe);
}
gebaut=1;
bald();
setInterval(()=>{if($('bb').hidden) bald();},30000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&$('bb').hidden) bald();});

// Nachtruhe mit einem Tipp: startet bei GitHub die Aufgabe ruhe.yml
(()=>{
  const n=$('nr'), API='https://api.github.com/repos/MertkanBln/ebay-melder/';
  const hol=k=>{try{return localStorage.getItem(k)}catch(e){return null}};
  const leg=(k,v)=>{try{v===null?localStorage.removeItem(k):localStorage.setItem(k,v)}catch(e){}};
  let an=n.dataset.an=='1', zeit=n.dataset.zeit, schluessel=hol('appkey'), danach=null;
  try{ // eben umgeschaltet, aber die Seite ist noch nicht neu gebaut
    const m=JSON.parse(hol('ruhe'));
    if(m&&m.zeit>+n.dataset.bau){
      an=m.an;zeit=m.uhr||zeit;
      if(m.offen) setTimeout(async()=>{ // App wurde beim Speichern geschlossen: nachsehen
        if(laeuft) return;
        const ok=await bestaetigt(an,zeit);
        if(laeuft) return;
        if(ok) setze(an,zeit,0);
        else{
          echt={an:n.dataset.an=='1',zeit:n.dataset.zeit};
          zurueck('Die Nachtruhe wurde beim letzten Mal nicht gespeichert. Bitte nochmal einstellen.');
        }
      },0);
    }
  }catch(e){}
  const text=t=>{
    n.innerHTML="<svg viewBox='0 0 24 24' width='17' height='17' fill='currentColor' aria-hidden='true'><path d='M20.5 14.6A8.6 8.6 0 0 1 9.4 3.5a.6.6 0 0 0-.8-.7 9.6 9.6 0 1 0 12.6 12.6.6.6 0 0 0-.7-.8z'/></svg>";
    n.append(t);
  };
  const zeig=()=>{
    $('nk').classList.toggle('an',an);
    n.setAttribute('aria-pressed',an);
    text(an?'Ruhe '+zeit+' Uhr':'Ruhe aus');
  };
  const sag=t=>{$('nm').textContent=t;$('nm').hidden=!t;};
  const kopf=()=>({...(schluessel?{Authorization:'Bearer '+schluessel}:{}),Accept:'application/vnd.github+json'});
  function frage(text){
    nur('b3');
    $('bd').hidden=$('bb').hidden=false;
    $('sm').textContent=text||'';
    $('sk').value='';
  }
  async function bestaetigt(ziel,uhr){
    for(let i=0;i<24;i++){
      if(i) await new Promise(f=>setTimeout(f,2500));
      try{
        const a=await fetch(API+'contents/ruhe.txt?t='+Date.now(),{cache:'no-store',
          headers:{...kopf(),Accept:'application/vnd.github.raw+json'}});
        if(!a.ok) continue;
        const t=(await a.text()).split('\\n').filter(z=>!z.startsWith('#')).join(' ');
        if(/aus/i.test(t)!=ziel&&t.replace(/\\s/g,'').includes(uhr.replace('–','-'))) return true;
      }catch(e){}
    }
    return false;
  }
  // Der Knopf springt sofort um. GitHub speichert im Hintergrund, bei Fehlern springt er zurück.
  let echt={an,zeit}, wunsch=null, laeuft=false;
  const setze=(ziel,uhr,offen)=>{
    an=ziel;zeit=uhr;zeig();
    leg('ruhe',JSON.stringify({an,uhr,offen,zeit:Math.floor(Date.now()/1000)}));
  };
  function zurueck(text){
    wunsch=null;an=echt.an;zeit=echt.zeit;zeig();
    leg('ruhe',JSON.stringify({an,uhr:zeit,offen:0,zeit:Math.floor(Date.now()/1000)}));
    sag(text);
  }
  function schalte(ziel,uhr){
    if(!schluessel){danach=()=>schalte(ziel,uhr);return frage();}
    wunsch={ziel,uhr};setze(ziel,uhr,1);sag('');
    if(!laeuft) speichere();
  }
  async function speichere(){
    laeuft=true;
    while(wunsch){
      const {ziel,uhr}=wunsch;
      wunsch=null;
      if(ziel==echt.an&&uhr==echt.zeit){setze(ziel,uhr,0);continue;}
      let code=0;
      try{
        code=(await fetch(API+'actions/workflows/ruhe.yml/dispatches',{method:'POST',keepalive:true,
          headers:kopf(),body:JSON.stringify({ref:'main',inputs:{stand:ziel?'an':'aus',zeit:uhr.replace('–','-')}})})).status;
      }catch(e){}
      if(code==204||code==200){
        if(await bestaetigt(ziel,uhr)){
          echt={an:ziel,zeit:uhr};
          if(!wunsch) setze(ziel,uhr,0);
        }else zurueck('Die Nachtruhe wurde nicht bestätigt. Bitte die Seite in einer Minute neu laden und nachsehen.');
      }else if(code==401){
        zurueck('');
        schluessel=null;leg('appkey',null);danach=()=>schalte(ziel,uhr);
        frage('Der Schlüssel stimmt nicht oder ist abgelaufen.');
      }else if(code==403||code==404)
        zurueck('Das hat GitHub abgelehnt. Beim Schlüssel fehlt das Recht „Actions: Read and write“, oder die Datei ruhe.yml fehlt noch.');
      else zurueck('Hat nicht geklappt. Bitte gleich nochmal versuchen.'+(code?' ('+code+')':''));
    }
    laeuft=false;
  }
  n.onclick=()=>schalte(!an,zeit);
  for(let h=0;h<24;h++) ['zv','zb'].forEach(i=>$(i).add(new Option(h+' Uhr',h)));
  $('nz').onclick=()=>{
    const [v,b]=zeit.split('–');
    $('zv').value=parseInt(v);$('zb').value=parseInt(b);$('zm').textContent='';
    nur('b4');
    $('bd').hidden=$('bb').hidden=false;
  };
  $('zs').onclick=()=>{
    if($('zv').value==$('zb').value){$('zm').textContent='Von und Bis müssen verschieden sein.';return;}
    zu();schalte(true,$('zv').value+'–'+$('zb').value);
  };
  $('sx').onclick=$('zx').onclick=zu;
  $('ss').onclick=()=>{
    const v=$('sk').value.trim().replace(/^Bearer\\s+/i,'');
    if(!/^(github_pat_|ghp_)\\w{20,}$/.test(v)){$('sm').textContent='Der Schlüssel fängt mit github_pat_ an. Bitte ganz einsetzen.';return;}
    schluessel=v;leg('appkey',v);$('sk').value='';zu();danach();
  };
  zeig();

  // Produkte: Liste steht in produkte.txt, geändert wird sie von produkt.yml
  let suchen=null, arbeitet=false;
  const lies=t=>{
    const m=new Map();
    t.replace(/^\\uFEFF/,'').split(/\\r?\\n/).forEach(z=>{
      const pause=z.startsWith('#pause ');
      if(pause) z=z.slice(7); else if(!z.trim()||z.trim().startsWith('#')) return;
      const name=z.split('|')[0].trim(), k=name.toLowerCase();
      if(!name) return;
      const x=m.get(k)||{name,an:0,aus:0,push:'alle',bis:0}, pu=z.split('|').map(t=>t.trim()).find(t=>t.startsWith('push='));
      if(pu) x.push=pu.slice(5);
      const bi=z.split('|').map(t=>t.trim()).find(t=>/^bis=[0-9]+([.][0-9]+)?$/.test(t));
      if(bi) x.bis=+bi.slice(4);
      pause?x.aus++:x.an++;
      m.set(k,x);
    });
    return [...m.values()];
  };
  async function hole(){
    const a=await fetch(API+'contents/produkte.txt?t='+Date.now(),{cache:'no-store',
      headers:{...kopf(),Accept:'application/vnd.github.raw+json'}});
    if(!a.ok) throw a.status;
    return lies(await a.text());
  }
  const meld=t=>{$('pm').textContent=t;$('pm').hidden=!t;};
  // Wunschpreis: das Handy klingelt nur bis zu diesem Preis, Versand eingerechnet
  const euro=n=>n.toLocaleString('de-DE',{minimumFractionDigits:n%1?2:0,maximumFractionDigits:2});
  const lesePreis=t=>{
    t=t.replace(/[^0-9,.]/g,'').replace(/[.](?=[0-9]{3}(?![0-9]))/g,'').replace(',','.');
    const n=Math.round(parseFloat(t)*100)/100;
    return n>0&&n<100000?n:0;
  };
  function preisFeld(x){
    const z=document.createElement('div'), s=document.createElement('span'), k=document.createElement('small'), l=document.createElement('label'), i=document.createElement('input');
    z.className='wp'+(x.bis?' ein':'');
    k.textContent=x.bis?'klingelt nur bis '+euro(x.bis)+' € mit Versand':'klingelt bei jedem Preis';
    s.append('Wunschpreis',k);
    i.type='text';i.inputMode='decimal';i.enterKeyHint='done';i.autocomplete='off';i.placeholder='egal';i.maxLength=8;
    i.value=x.bis?euro(x.bis):'';i.dataset.n=x.name;
    i.setAttribute('aria-label','Wunschpreis für '+x.name+' in Euro');
    i.onfocus=()=>i.select();
    i.onkeydown=e=>{if(e.key=='Enter'){e.preventDefault();i.blur();}};
    i.onchange=()=>{
      const n=lesePreis(i.value);
      if(!n&&/[^0,.€ ]/.test(i.value)){i.value=x.bis?euro(x.bis):'';return meld('Bitte nur eine Zahl eingeben, zum Beispiel 25.');}
      if(n==x.bis){i.value=x.bis?euro(x.bis):'';return;}
      aendere('preis',x.name,n);
    };
    l.append('bis',i,'€');z.append(s,l);
    return z;
  }
  function male(){
    const tippt=document.activeElement;
    if(tippt&&tippt.closest&&tippt.closest('.wp')){tippt.addEventListener('blur',()=>setTimeout(male),{once:true});return;}
    const aktiv=(suchen||[]).filter(x=>x.an);
    $('pl').replaceChildren(...(suchen||[]).map(x=>{
      const z=document.createElement('div'), t=document.createElement('div'), s=document.createElement('small');
      const p=document.createElement('button'), w=document.createElement('button');
      z.className='pz'+(x.an?'':' zz');
      s.textContent=(x.an?'Sucht':'Pausiert')+(offen(x.name)?' · wird gespeichert':'');
      t.append(x.name,s);
      p.textContent=x.an?'Pause':'Weiter';
      w.textContent='Löschen';w.className='rot';
      p.setAttribute('aria-label',x.name+': '+p.textContent);
      w.setAttribute('aria-label',x.name+' löschen');
      const einzig=x.an&&aktiv.length==1;
      const zuletzt=()=>meld('Eine Suche muss aktiv bleiben. Füge erst eine neue hinzu.');
      p.onclick=()=>einzig?zuletzt():aendere(x.an?'pause':'weiter',x.name);
      w.onclick=()=>{
        if(einzig) return zuletzt();
        if(w.textContent=='Löschen'){w.textContent='Sicher?';setTimeout(()=>{w.textContent='Löschen';},4000);return;}
        aendere('weg',x.name);
      };
      z.append(t,p,w);
      if(x.an){
        const g=document.createElement('div');
        g.className='sg';g.setAttribute('role','group');g.setAttribute('aria-label','Push für '+x.name);
        [['alle','Alle'],['deals','🔥 Nur Deals'],['aus','Kein Push']].forEach(([m,wort])=>{
          const b=document.createElement('button');
          b.textContent=wort;b.setAttribute('aria-pressed',x.push==m);
          b.onclick=()=>{if(x.push!=m) aendere(m,x.name);};
          g.append(b);
        });
        z.append(g);
        if(x.push!='aus') z.append(preisFeld(x));
      }
      return z;
    }));
  }
  const warte=ms=>new Promise(f=>setTimeout(f,ms));
  async function neueSeite(){
    for(let i=0;i<20;i++){
      await warte(12000);
      const v=await neuer();
      if(!v) continue;
      frischeSeite=v;
      if($('bb').hidden) ladeNeu(v); else if(!arbeitet) meld('Fertig! Die Seite zeigt beim Schließen alles Neue.');
      return;
    }
  }
  function oeffne(){
    nur('b5');
    $('bd').hidden=$('bb').hidden=false;
    document.body.style.overflow='hidden';
    male();
  }
  // Änderungen gelten in der Liste sofort und werden der Reihe nach gespeichert
  let auftraege=[];
  const klingel=a=>['alle','deals','aus'].includes(a), perPush=a=>klingel(a)||a=='preis', gleich=(a,b)=>a.toLowerCase()==b.toLowerCase();
  const offen=name=>auftraege.some(a=>gleich(a.name,name));
  function wende(l,{aktion,name,wert}){
    const x=l.find(y=>gleich(y.name,name));
    if(aktion=='weg') return l.filter(y=>y!=x);
    if(!x) return aktion=='neu'?[...l,{name,an:1,aus:0,push:'alle',bis:0}]:l;
    return l.map(y=>y!=x?y:aktion=='preis'?{...y,bis:wert}:klingel(aktion)?{...y,push:aktion}
      :aktion=='pause'?{...y,an:0,aus:y.an+y.aus}:{...y,an:y.an+y.aus,aus:0});
  }
  function aendere(aktion,name,wert){
    if(!schluessel){danach=()=>{oeffne();aendere(aktion,name,wert);};return frage();}
    // Push zweimal schnell umgestellt: nur die letzte Wahl speichern
    if(klingel(aktion)) auftraege=auftraege.filter((a,i)=>!i&&arbeitet||!klingel(a.aktion)||!gleich(a.name,name));
    if(aktion=='preis') auftraege=auftraege.filter((a,i)=>!i&&arbeitet||a.aktion!='preis'||!gleich(a.name,name));
    auftraege.push({aktion,name,wert});
    suchen=wende(suchen||[],{aktion,name,wert});
    if(aktion=='neu') $('pn').value='';
    meld(aktion=='neu'||aktion=='weiter'?'„'+name+'“ wird ab jetzt gesucht. Die Angebote stehen in etwa zwei Minuten auf der Seite.'
      :aktion=='preis'?(wert?'Dein Handy klingelt nur noch bis '+euro(wert)+' € mit Versand. Bei Auktionen zählt das aktuelle Gebot.':'Kein Wunschpreis mehr, der Preis ist egal.')
      :aktion=='alle'?'Dein Handy klingelt bei jedem neuen Angebot.'
      :aktion=='deals'?'Dein Handy klingelt nur noch bei 🔥 Deals.'
      :aktion=='aus'?'Dafür bleibt dein Handy still, die Angebote stehen weiter auf der Seite.'
      :aktion=='pause'?'Pausiert. Dafür kommen keine Nachrichten mehr.':'Gelöscht.');
    male();
    if(!arbeitet) speichereSuchen();
  }
  async function speichereSuchen(){
    arbeitet=true;
    let neuBauen=false;
    while(auftraege.length){
      const {aktion,name,wert}=auftraege[0];
      let code=0, ok=false, liste=null;
      try{
        code=(await fetch(API+'actions/workflows/'+(perPush(aktion)?'push':'produkt')+'.yml/dispatches',{method:'POST',keepalive:true,
          headers:kopf(),body:JSON.stringify({ref:'main',inputs:aktion=='preis'?{modus:aktion,name,preis:wert?String(wert):''}:klingel(aktion)?{modus:aktion,name}:{aktion,name}})})).status;
      }catch(e){}
      if(code==204||code==200){
        for(let i=0;i<24&&!ok;i++){
          await warte(2500);
          try{
            liste=await hole();
            const x=liste.find(y=>gleich(y.name,name));
            ok=aktion=='preis'?!!x&&x.bis==wert:klingel(aktion)?!!x&&x.push==aktion:aktion=='weg'?!x:!!x&&(aktion=='pause'?!x.an:x.an>0);
          }catch(e){}
        }
      }
      if(ok){
        auftraege.shift();
        suchen=auftraege.reduce(wende,liste);
        neuBauen=neuBauen||!perPush(aktion);
        male();
        continue;
      }
      // Fehler: Liste zeigt wieder, was wirklich gespeichert ist
      auftraege=[];
      try{suchen=await hole();}catch(e){}
      male();
      if(code==401){
        schluessel=null;leg('appkey',null);danach=()=>{oeffne();aendere(aktion,name,wert);};
        frage('Der Schlüssel stimmt nicht oder ist abgelaufen.');
      }else meld(code==204||code==200?'„'+name+'“ wurde noch nicht bestätigt. Bitte in einer Minute nochmal nachsehen.'
        :code==403||code==404?'Das hat GitHub abgelehnt. Die Datei '+(perPush(aktion)?'push':'produkt')+'.yml fehlt noch, oder beim Schlüssel fehlt das Recht „Actions: Read and write“.'
        :'„'+name+'“ wurde nicht gespeichert. Bitte gleich nochmal versuchen.'+(code?' ('+code+')':''));
    }
    arbeitet=false;male();
    if(neuBauen) neueSeite();
  }
  $('np').onclick=async()=>{
    if(!arbeitet) meld(suchen?'':'Deine Suchen werden geladen …');
    oeffne();
    if(arbeitet) return;
    try{suchen=await hole();if(!arbeitet){male();if($('pm').textContent.includes('geladen')) meld('');}}
    catch(e){meld('Deine Suchen konnten nicht geladen werden. Bitte gleich nochmal öffnen.');}
  };
  $('px').onclick=zu;
  // Von Markt → Neuheiten: die Suche steht schon im Feld, nur noch Hinzufügen tippen
  const vorschlag=new URLSearchParams(location.search).get('suche');
  if(vorschlag){
    const u=new URL(location.href);u.searchParams.delete('suche');history.replaceState(null,'',u);
    $('np').onclick().then(()=>{
      $('pn').value=vorschlag.replace(/[^\\wäöüÄÖÜßé& -]/g,' ').trim().slice(0,80);
      if(!$('pm').textContent) meld('Die Suche ist vorbereitet. Tippe auf „Hinzufügen“, dann klingelt dein Handy bei neuen Angeboten.');
    });
  }
  $('pf').onsubmit=e=>{
    e.preventDefault();
    const name=$('pn').value.replace(/[|#()"]/g,' ').trim().split(/\\s+/).join(' ');
    document.activeElement.blur();
    if(name.split(' ').length<2) return meld('Bitte mindestens zwei Wörter, sonst kommen viel zu viele Angebote.');
    const da=(suchen||[]).find(x=>x.name.toLowerCase()==name.toLowerCase());
    if(da&&da.an) return meld('Danach wird schon gesucht.');
    if((suchen||[]).reduce((s,x)=>s+x.an,0)>=12) return meld('Es laufen schon 12 Suchen. Pausiere oder lösche erst eine.');
    aendere('neu',name);
  };
})();
"""


def zeitpunkt(wort, datum, klasse):
    if not datum:
        return ""
    zeit = datetime.fromisoformat(datum.replace("Z", "+00:00"))
    zeit = zeit.astimezone(ZoneInfo("Europe/Berlin"))
    text = zeit.strftime("%d.%m.%Y, %H:%M")
    return f"<div class='{klasse}'>{wort}:<br>{text} Uhr</div>"


def suche_guenstig(begriff, ab, start):
    """Neue Sofort-Käufe, billigste zuerst (Preis mit Versand)"""
    return abruf(BASIS + urllib.parse.urlencode({
        "q": begriff, "sort": "price", "limit": 200, "offset": start,
        "filter": f"price:[{ab}..5000],priceCurrency:EUR,"
                  "buyingOptions:{FIXED_PRICE},conditions:{NEW}",
    }), kopf=KOPF)


VERGLEICH = [], {}, 0  # Amazon-Zeilen, ihre eBay-Angebote und die Uhrzeit, auch für den Reiter Markt


def ebay_vergleich(seite):
    """Günstigster deutscher Sofort-Kauf je Amazon-Artikel, {} wenn nicht geprüft.
    Baut die Seite zweimal kurz nacheinander, gilt das letzte Ergebnis weiter."""
    global VERGLEICH
    zeilen = re.search(r"const R=`(.*?)`", seite, re.DOTALL)[1].strip().splitlines()
    try:
        alt = abruf(f"{SEITE}vergleich.json?t={int(time.time())}")
        if alt["zeilen"] != zeilen:
            raise ValueError("andere Liste")
    except Exception:
        alt = {"zeit": 0, "beste": {}}
    alter = time.time() - alt["zeit"]
    if TEMPO and alter > TEMPO * 60:
        try:
            werte = {p[0]: p[2] / 100 for p in (preise or {"p": []})["p"]}
            beste = vergleiche(zeilen, suche_guenstig, {a: werte[n] for a, n in AMAZON.items() if n in werte})
            if beste:
                alt, alter = {"zeit": int(time.time()), "beste": beste}, 0
        except Exception as fehler:  # der Vergleich darf die Seite nie aufhalten
            print("Amazon-Vergleich übersprungen:", repr(fehler))
    if alter > 5.5 * 3600:  # eBay erlaubt höchstens 6 Stunden alte Angebote
        alt = {"zeit": 0, "beste": {}}
    with open("_site/vergleich.json", "w", encoding="utf-8") as f:
        json.dump({**alt, "zeilen": zeilen}, f, ensure_ascii=False, separators=(",", ":"))
    beste = alt["beste"]
    VERGLEICH = zeilen, beste, alt["zeit"]
    print("Amazon-Vergleich:", sum(map(bool, beste.values())), "von", len(zeilen),
          f"mit eBay-Preis, {alter / 60:.0f} Min alt" if beste else "mit eBay-Preis")
    return beste
LAENDER = {
    "DE": "Deutschland", "AT": "Österreich", "FR": "Frankreich",
    "IT": "Italien", "ES": "Spanien", "NL": "Niederlande", "BE": "Belgien",
    "PL": "Polen", "GB": "Großbritannien", "US": "USA", "CH": "Schweiz",
    "JP": "Japan", "CN": "China", "HK": "Hongkong", "CA": "Kanada",
    "AU": "Australien", "PT": "Portugal", "IE": "Irland", "CZ": "Tschechien",
}
EU = set("DE AT BE BG HR CY CZ DK EE FI FR GR HU IE IT LV LT LU MT NL PL PT "
         "RO SK SI ES SE".split())
SPRACHE_KLAR = {
    "de": r"\bdeutsche?[rsn]?\b|\bgerman\b|\bger\b|🇩🇪",
    "en": r"\benglisc?he?[rsn]?\b|\benglish\b|\beng\b|🇬🇧|🇺🇸",
}
SPRACHE_WOHL = {
    "de": r"kollektion|\bjahre\b|liberlo|gortrom|intelleon|sammelkarten",
    "en": r"collection|celebration|cinderace|rillaboom|\binteleon|sealed",
}


def sprache(titel):
    for muster in (SPRACHE_KLAR, SPRACHE_WOHL):
        da = [s for s, m in muster.items() if re.search(m, titel, re.IGNORECASE)]
        if da:
            return " ".join(da)
    return "x"


def in_euro(wert):
    return f"{wert:.2f}".replace(".", ",") + " €"


def versand(a):
    kosten = []
    for option in a.get("shippingOptions") or []:
        preis = option.get("shippingCost") or {}
        if preis.get("value") is not None and preis.get("currency", "EUR") == "EUR":
            kosten.append(float(preis["value"]))
    return min(kosten) if kosten else None


def fehler_zeilen(a):
    """Flamen → Flammen, damit man sofort sieht, was falsch ist"""
    if not a.get("_fehler"):
        return ""
    return (f"<div class='fe{' gross' if tipp.gross(a['_fehler']) else ''}'>" + "".join(
        f"<div><s>{html.escape(f)}</s> <span aria-label='richtig'>→</span> <b>{html.escape(r)}</b></div>"
        for f, r in a["_fehler"]) + "</div>")


def karte(a, bestes=False):
    auktion = "AUCTION" in a.get("buyingOptions", [])
    preis = a.get("currentBidPrice") if auktion else None
    preis = preis or a.get("price") or {}
    wert = float(preis.get("value", 0))
    euro = f"{wert:.2f}".replace(".", ",")
    waehrung = preis.get("currency", "EUR").replace("EUR", "€")
    bild = a.get("image") or (a.get("thumbnailImages") or [{}])[0]
    bild = html.escape(bild.get("imageUrl", ""))
    link = html.escape(a.get("itemWebUrl", ""))
    titel = html.escape(a["title"])
    art = "auktion" if auktion else "sofort"
    text = "Auktion" if auktion else "Sofort-Kauf"
    datum = a.get("itemCreationDate", "")
    ende = (a.get("itemEndDate") or "") if auktion else ""
    porto = versand(a)
    gesamt = wert + (porto or 0)
    if porto is None:
        porto_text = "Versand: siehe eBay<br><b>Gesamt offen</b>"
    elif porto == 0:
        porto_text = f"Versand gratis<br><b>{in_euro(gesamt)} gesamt</b>"
    else:
        porto_text = f"+ {in_euro(porto)} Versand<br><b>{in_euro(gesamt)} gesamt</b>"
    land = (a.get("itemLocation") or {}).get("country", "")
    zone = "de" if land == "DE" else "eu" if land in EU else "welt" if land else "x"
    ort = html.escape(LAENDER.get(land, land)) or "Standort unbekannt"
    ort += {
        "welt": "<br><em>Zoll/Steuer möglich</em>",
        "x": "<br>Bitte bei eBay prüfen",
    }.get(zone, "<br>Kein Zoll")
    if auktion:
        gebote = a.get("bidCount")
        zusatz = ("🔨 Gebote: siehe eBay" if gebote is None
                  else "🔨 Noch kein Gebot" if gebote == 0
                  else "🔨 1 Gebot" if gebote == 1 else f"🔨 {gebote} Gebote")
    elif "BEST_OFFER" in a.get("buyingOptions", []):
        zusatz = "💬 Preisvorschlag"
    else:
        zusatz = "Festpreis"
    cm_zeile, gespart, cm_preis, deal = cm_vergleich(a, gesamt, auktion, porto)
    weg_damit = any(re.search(m, a["title"], re.IGNORECASE) for m in AUSBLENDEN)
    return "".join([
        f"<div class='k' data-t='{titel.lower()}'",
        f" data-a='{art}' data-p='{gesamt:.2f}' data-s='{sprache(a['title'])}'",
        f" data-l='{zone}' data-u='{int(weg_damit)}' data-d='{datum}'",
        f" data-c='{gespart}' data-cm='{cm_preis}'",
        f" data-f='{'gross' if tipp.gross(a['_fehler']) else 'klein'}'" if a.get("_fehler") else "",
        f" data-id='{html.escape(nummer(a['itemId']))}' data-e='{ende}'>",
        "<button class='hz' aria-label='Merken'>♡</button>",
        "<span class='bl'>" + ("<span class='best'>🏆 Günstigstes</span>"
                               if bestes else "")
        + ("<span class='feuer'>🔥 Deal</span>" if deal else "")
        + (("<span class='tipp'>Großer Fehler</span>" if tipp.gross(a["_fehler"])
              else "<span class='tipp klein'>Kleiner Fehler</span>") if a.get("_fehler") else "")
        + ("<span class='tipp foto'>Per Bild</span>" if a.get("_bild") else "") + "</span>",
        f"<a href='{link}'>",
        f"<img loading='lazy' src='{bild}' alt=''>",
        f"<div><div class='t'>{titel}</div>",
        fehler_zeilen(a),
        f"<div class='p'>{euro} {waehrung}</div>",
        f"<div class='v'>{porto_text}</div>",
        cm_zeile,
        f"<span class='a {art}'>{text}</span>",
        f"<div class='x{' b' if auktion else ''}'>{zusatz}</div>",
        f"<div class='d'>📍 {ort}</div>",
        zeitpunkt("Eingestellt", datum, "d"),
        zeitpunkt("Endet", ende, "d e")
        or "<div class='d so'>Sofort-Kauf:<br>Solange verfügbar</div>",
        "</div></a>",
        "<div class='w'></div>" if ende else
        f"<div class='kn'><a href='{link}'>🛒 Ansehen</a></div>",
        "</div>",
    ])


jetzt = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M")
# Reiter: nur für Seiten, die es im Repository gibt
REITER = [("heute.html", "Heute", "heute.html"), ("./", "eBay", None), ("amazon.html", "Amazon", "amazon.html"),
          ("paypal.html", "PayPal", "paypal.html"),
          ("sammlung.html", "Sammlung", "sammlung.html"),
          ("markt.html", "Markt", "markt.html")]
NAME = "DealBär"
SYMBOL = os.path.exists("symbol.png")
BAU = int(time.time())
KOPFZEILEN = f"<meta name='apple-mobile-web-app-title' content='{NAME}'>"
# holt automatisch die neue Seite, wenn das Handy noch eine alte zeigt
KOPFZEILEN += "<script>" + """(()=>{let weg=0;
window.neuer=async()=>{try{
  const v=(await(await fetch('version.json?t='+Date.now(),{cache:'no-store'})).json()).v;
  return v>BAU?v:0;
}catch(e){return 0}};
window.ladeNeu=v=>{const u=new URL(location.href);
  if(u.searchParams.get('v')==v) return;
  u.searchParams.set('v',v);location.replace(u);};
const pruefe=async()=>{const v=await neuer(), a=document.activeElement;
  if(v&&!(a&&a.tagName=='INPUT')&&!document.querySelector('[role=dialog]:not([hidden])')) ladeNeu(v);};
pruefe();
document.addEventListener('visibilitychange',()=>{
  if(document.hidden) weg=Date.now(); else if(weg&&Date.now()-weg>600000) pruefe();});
})()""".replace("BAU", str(BAU)) + "</script>"
if SYMBOL:
    KOPFZEILEN += ("<link rel='apple-touch-icon' href='symbol.png'>"
                   "<link rel='icon' type='image/png' href='symbol.png'>")
REITER = [t for t in REITER if t[2] is None or os.path.exists(t[2])]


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


def ruhe_knopf():
    """Knopf, der die Nachtruhe mit einem Tipp an- oder ausschaltet"""
    zeit = "4–11"
    try:
        with open("ruhe.txt", encoding="utf-8-sig") as f:
            rest = " ".join(z for z in f.read().splitlines()
                            if not z.lstrip().startswith("#"))
        fund = re.search(r"(\d{1,2}(?::\d{2})?)\s*-\s*(\d{1,2}(?::\d{2})?)", rest)
        if fund:
            zeit = f"{fund[1]}–{fund[2]}"
    except (OSError, UnicodeDecodeError):
        pass
    an = "1" if lade_ruhe() else "0"
    return (f"<div class='sp' id='nk'><button id='nr' data-an='{an}' data-zeit='{zeit}' "
            f"data-bau='{int(time.time())}'>🌙 Ruhe</button>"
            "<button id='nz' aria-label='Uhrzeit der Nachtruhe ändern'>▾</button></div>")


# --- Dunkel und Hell: gleiche Seiten, nur andere Farbwerte ---
FARBEN = {  # Farbe im dunklen Design: (Name, dunkel, hell)
    "#0e1117": ("bg", "#0e1117", "#f3f4f8"), "#171b25": ("ka", "#171b25", "#ffffff"),
    "#1f2533": ("fe", "#1f2533", "#eef0f6"), "#2a3040": ("li", "#2a3040", "#d9dde8"),
    "#39425a": ("l2", "#39425a", "#c3c9d8"), "#eef": ("tx", "#eeeeff", "#161a24"),
    "#fff": ("wt", "#ffffff", "#161a24"), "#c9d0e0": ("t2", "#c9d0e0", "#3c4458"),
    "#a2abc0": ("t3", "#a2abc0", "#5d667c"), "#8b93a7": ("t4", "#8b93a7", "#5d667c"),
    "#6d768b": ("t5", "#6d768b", "#7b8499"), "#566": ("t6", "#555566", "#9aa1b2"),
    "#ffcb05": ("gt", "#ffcb05", "#7a5600"), "#7fd6a8": ("gr", "#7fd6a8", "#13713f"),
    "#3fa676": ("g2", "#3fa676", "#3fa676"), "#ff8a80": ("ro", "#ff8a80", "#c0271c"),
    "#9ecbff": ("bl", "#9ecbff", "#1b57ad"), "#ffb74d": ("am", "#ffb74d", "#8a4b00"),
    "rgba(14,17,23,.8)": ("hz", "rgba(14,17,23,.8)", "rgba(255,255,255,.9)"),
}
FARBWERTE = (
    ":root{" + "".join(f"--d{n}:{d};" for n, d, _ in FARBEN.values()) + "--dku:#ffcb05}"
    ":root.hell{" + "".join(f"--d{n}:{h};" for n, _, h in FARBEN.values()) + "--dku:#b98500}"
)
# Regeln mit eigener farbiger Fläche bleiben in beiden Designs gleich
FESTE = (".a{", ".cm a{", ".neu{", ".alarm{", ".un b{", "#c{")


def farbig(css):
    def regel(m):
        kopf, inhalt = m[1], m[2]
        if (kopf.strip() + "{").endswith(FESTE):
            return m[0]
        teile = []
        for teil in inhalt.split(";"):
            flaeche = teil.strip().startswith("background")
            for farbe, (name, _, _) in FARBEN.items():
                if flaeche and farbe in ("#ffcb05", "#fff"):
                    continue  # gelbe und weiße Flächen bleiben
                teil = re.sub(re.escape(farbe) + r"(?![0-9a-zA-Z])", f"var(--d{name})", teil)
            teile.append(teil)
        return kopf + "{" + ";".join(teile) + "}"
    css = css.replace(":root{color-scheme:dark}", ":root{color-scheme:dark}:root.hell{color-scheme:light}")
    return re.sub(r"([^{}]+)\{([^{}]*)\}", regel, css)


MENUE_CSS = FARBWERTE + """
.kopf{display:flex;gap:6px;margin-bottom:16px}
.kopf .tabs{display:flex;flex:1;min-width:0;gap:0;margin:0;padding:4px}
.kopf .tabs a{flex:1 1 auto;padding:0 3px;font-size:13px;letter-spacing:-.1px}
.kopf .tabs a.an{font-weight:700}
.kopf .tabs a[data-n=Heute]{flex:0 0 33px;padding:0}
@media(max-width:384px){.kopf .tabs{overflow-x:auto;scrollbar-width:none}.kopf .tabs a{padding:0 7px}}
#mn{flex:none;display:grid;place-items:center;width:46px;margin:0;padding:0;
border:1px solid var(--dli);border-radius:16px;background:var(--dka);color:var(--dgt)}
.un .plus{color:#7fd6a8!important}
.un .minus{color:#ff8a80!important}
#mo{position:fixed;inset:0;z-index:18;background:rgba(0,0,0,.6)}
#ms{position:fixed;left:0;right:0;bottom:0;z-index:19;box-sizing:border-box;max-width:520px;
max-height:92vh;overflow-y:auto;margin:0 auto;padding:20px 16px calc(18px + env(safe-area-inset-bottom));
border-top:1px solid var(--dli);border-radius:20px 20px 0 0;background:var(--dka);color:var(--dtx);
font-family:-apple-system,system-ui,sans-serif;text-align:left}
#ms h2{margin:0 0 18px;font-size:24px;color:var(--dtx)}
#ms h3{margin:0 0 8px;font-size:16px;font-weight:600;color:var(--dt2)}
#ms p{margin:8px 0 16px;font-size:14px;line-height:1.4;color:var(--dt3)}
#ms button{margin:0;font-family:inherit;cursor:pointer}
#ma{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;padding:4px;margin-bottom:24px;
border-radius:14px;background:var(--dfe)}
#ma button{display:flex;align-items:center;justify-content:center;gap:7px;min-height:46px;padding:0;
border:0;border-radius:11px;background:none;color:var(--dt2);font-size:15px;font-weight:600}
#ma button[aria-pressed=true]{background:#ffcb05;color:#111;font-weight:800}
#mr{border:1px solid var(--dli);border-radius:14px;background:var(--dbg)}
#mr div{display:flex;align-items:center;gap:12px;min-height:54px;padding-left:14px;
border-top:1px solid var(--dli);border-radius:14px;font-size:17px;font-weight:600;color:var(--dtx);
-webkit-user-select:none;user-select:none}
#mr div:first-child{border-top-color:transparent}
#mr b{width:20px;font-size:14px;color:var(--dt3)}
#mr span{flex:1}
#mr button{display:grid;place-items:center;width:58px;height:54px;padding:0;border:0;background:none;
color:var(--dt2);touch-action:none}
#mr .zieht{position:relative;z-index:1;background:var(--dfe);outline:1px solid #ffcb05;
box-shadow:0 8px 20px rgba(0,0,0,.35)}
#mf{display:block;width:100%;min-height:52px;border:0;border-radius:12px;background:#ffcb05;
color:#111;font-size:18px;font-weight:800}
#mc{display:flex;align-items:center;gap:12px;width:100%;min-height:58px;padding:0 14px;margin-bottom:24px!important;
border:1px solid var(--dli);border-radius:14px;background:var(--dbg);color:var(--dtx);font-size:17px;
font-weight:600;text-align:left}
#bf{display:flex;align-items:center;gap:12px;width:100%;min-height:62px;padding:8px 14px;margin-bottom:24px!important;
  border:1px solid var(--dli);border-radius:14px;background:var(--dbg);color:var(--dtx);font-size:17px;font-weight:700;text-align:left}
#bf span{flex:1}
#bf small{display:block;margin-top:2px;color:var(--dt3);font-size:13px;font-weight:400;line-height:1.35}
#bf i{flex:none;position:relative;width:52px;height:32px;border-radius:16px;background:var(--dli);transition:background .15s}
#bf i::after{content:'';position:absolute;left:3px;top:3px;width:26px;height:26px;border-radius:50%;background:#fff;
  box-shadow:0 1px 3px rgba(0,0,0,.35);transition:transform .15s}
#bf[aria-checked=true] i{background:#3fa676}
#bf[aria-checked=true] i::after{transform:translateX(20px)}
#mc span{flex:1}
#mc small,.ch small{display:block;margin-top:2px;color:var(--dt3);font-size:13px;font-weight:400;line-height:1.35}
.pk{flex:none;width:12px;height:12px;border-radius:50%;background:var(--dt3)}
.pk.gut{background:#2eb872}
.pk.gelb{background:#f0a400}
.pk.rot{background:#e5483d}
#mn{position:relative}
#mn .pk{position:absolute;top:-3px;right:-3px;width:14px;height:14px;border:2px solid var(--dbg)}
#mg{margin:0 0 16px;padding:14px 16px;border-radius:14px;background:var(--dfe);font-size:18px;font-weight:700}
#ml{border:1px solid var(--dli);border-radius:14px;background:var(--dbg);margin-bottom:16px}
.ch{display:flex;align-items:center;gap:12px;padding:12px 14px;border-top:1px solid var(--dli);font-size:16px;
font-weight:600;color:var(--dtx)}
.ch:first-child{border-top:0}
.ch div{flex:1;min-width:0}
.ch a{flex:none;display:flex;align-items:center;min-height:44px;padding:0 12px;border:1px solid var(--dgt);
border-radius:10px;color:var(--dgt);font-size:14px;font-weight:700;text-decoration:none}
#ms #mz{width:100%;min-height:52px;border:1px solid var(--dli);border-radius:12px;background:var(--dfe);
color:var(--dtx);font-size:17px;font-weight:600}
#mo[hidden],#ms[hidden],#ms [hidden]{display:none}
"""
WECKER_BIS = "2027-12-28"  # Ablauf des Schlüssels melder-wecker
# läuft ganz am Anfang, damit nichts erst dunkel und dann hell aufblitzt
AUSSEHEN_JS = """(()=>{
const uhr=matchMedia('(prefers-color-scheme: light)');
window.aussehen=neu=>{
  let a='dunkel';
  try{if(neu) localStorage.setItem('aussehen',neu);a=localStorage.getItem('aussehen')||a;}catch(e){a=neu||a;}
  const hell=a=='hell'||a=='auto'&&uhr.matches;
  document.documentElement.classList.toggle('hell',hell&&!window.festesDesign);
  let m=document.querySelector('meta[name=theme-color]');
  if(!m){m=document.createElement('meta');m.name='theme-color';document.head.append(m);}
  m.content=hell&&!window.festesDesign?'#f3f4f8':window.festesDesign||'#0e1117';
  return a;
};
aussehen();
uhr.addEventListener('change',()=>aussehen());
addEventListener('storage',()=>aussehen());
})()"""
REIHE_JS = """(()=>{try{
const t=document.querySelector('.kopf .tabs'), f=JSON.parse(localStorage.getItem('reiter')||'[]');
const o=a=>{const i=f.indexOf(a.dataset.n);return i<0?(a.dataset.n=='Heute'?-1:99):i;};
[...t.children].sort((a,b)=>o(a)-o(b)).forEach(a=>t.append(a));
}catch(e){}})()"""


def zeichen(pfad, groesse=22):
    return (f"<svg viewBox='0 0 24 24' width='{groesse}' height='{groesse}' fill='none' "
            "stroke='currentColor' stroke-width='2.4' stroke-linecap='round' "
            f"stroke-linejoin='round' aria-hidden='true'><path d='{pfad}'/></svg>")


MENUE = (
    "<div id='mo' hidden></div><div id='ms' role='dialog' aria-labelledby='mt' hidden>"
    "<div id='m1'><h2 id='mt'>Einstellungen</h2><h3>Aussehen</h3><div id='ma'>"
    "<button type='button' data-a='dunkel'>"
    + zeichen("M20 14.5A8.2 8.2 0 0 1 9.5 4a8.2 8.2 0 1 0 10.5 10.5z", 18) + "Dunkel</button>"
    "<button type='button' data-a='hell'>"
    + zeichen("M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 "
              "1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4", 18) + "Hell</button>"
    "<button type='button' data-a='auto'>Automatisch</button></div>"
    "<button type='button' id='mc'><i class='pk'></i><span>Läuft alles?<small></small></span>"
    + zeichen("M9 5l7 7l-7 7", 18) + "</button>"
    "<h3>Suche</h3><button type='button' id='bf' role='switch' data-an='BILDAN' data-bau='BILDBAU'><span>Bildersuche"
    "<small id='bg'>Findet falsch geschriebene Angebote über das Foto</small></span><i></i></button>"
    "<h3>Reihenfolge der Reiter</h3><div id='mr'></div>"
    "<p>Am Griff rechts festhalten und nach oben oder unten ziehen.</p>"
    "<button type='button' id='mf'>Fertig</button></div>"
    "<div id='m2' hidden><h2>Läuft alles?</h2><div id='mg' role='status'></div><div id='ml'></div>"
    "<button type='button' id='mz'>Zurück</button></div></div><script>" + """(()=>{
const $=id=>document.getElementById(id), GRIFF="GRIFFSYMBOL";
const reihe=()=>[...document.querySelectorAll('.kopf .tabs a')];
const nummern=()=>[...$('mr').children].forEach((z,i)=>{z.firstChild.textContent=i+1;});
const farbe=()=>{const a=aussehen();document.querySelectorAll('#ma button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.a==a));};
function merken(){
  const f=[...$('mr').children].map(z=>z.dataset.n), t=document.querySelector('.kopf .tabs');
  f.forEach(n=>t.append(reihe().find(a=>a.dataset.n==n)));
  try{localStorage.setItem('reiter',JSON.stringify(f));}catch(e){}
  nummern();
}
function ziehen(z,g){
  let start=0, ab=0;
  const weiter=e=>{
    ab=e.clientY-start;
    const v=z.previousElementSibling, n=z.nextElementSibling;
    if(v&&ab<-v.offsetHeight/2){start-=v.offsetHeight;v.before(z);ab=e.clientY-start;nummern();}
    else if(n&&ab>n.offsetHeight/2){start+=n.offsetHeight;n.after(z);ab=e.clientY-start;nummern();}
    z.style.transform='translateY('+ab+'px)';
  };
  const ende=()=>{
    removeEventListener('pointermove',weiter);
    ['pointerup','pointercancel'].forEach(x=>removeEventListener(x,ende));
    z.classList.remove('zieht');z.style.transform='';merken();
  };
  g.onpointerdown=e=>{
    e.preventDefault();start=e.clientY;z.classList.add('zieht');
    addEventListener('pointermove',weiter);
    ['pointerup','pointercancel'].forEach(x=>addEventListener(x,ende));
  };
  g.onkeydown=e=>{
    const v=z.previousElementSibling, n=z.nextElementSibling;
    if(e.key=='ArrowUp'&&v) v.before(z); else if(e.key=='ArrowDown'&&n) n.after(z); else return;
    e.preventDefault();merken();g.focus();
  };
}
$('mn').onclick=()=>{
  $('mr').replaceChildren(...reihe().map(a=>{
    const z=document.createElement('div'), s=document.createElement('span'), g=document.createElement('button');
    z.dataset.n=a.dataset.n;s.textContent=a.dataset.n;g.type='button';g.innerHTML=GRIFF;
    g.setAttribute('aria-label',a.dataset.n+' verschieben');
    z.append(document.createElement('b'),s,g);ziehen(z,g);
    return z;
  }));
  nummern();farbe();
  $('m1').hidden=false;$('m2').hidden=true;pruefeAlles();
  $('mo').hidden=$('ms').hidden=false;document.body.style.overflow='hidden';
};
$('mo').onclick=$('mf').onclick=()=>{$('mo').hidden=$('ms').hidden=true;document.body.style.overflow='';};
document.querySelectorAll('#ma button').forEach(b=>b.onclick=()=>{aussehen(b.dataset.a);farbe();});

// Bildersuche an oder aus: gespeichert wird bei GitHub über bildersuche.yml
(()=>{
  const b=$('bf'), REPO='https://api.github.com/repos/MertkanBln/ebay-melder/', TEXT=$('bg').textContent;
  let an=b.dataset.an=='1', fertig=an, laeuft=false;
  const merk=(a,o)=>{try{localStorage.setItem('bildersuche',JSON.stringify({an:a,offen:o,zeit:Math.floor(Date.now()/1000)}))}catch(e){}};
  const zeig=t=>{b.setAttribute('aria-checked',an);$('bg').textContent=t||(an?TEXT:'Ausgeschaltet');};
  const key=()=>{try{return localStorage.getItem('appkey')}catch(e){return null}};
  const echt=async k=>{
    const a=await fetch(REPO+'contents/bildersuche.txt?t='+Date.now(),{cache:'no-store',headers:{Accept:'application/vnd.github.raw+json',...(k?{Authorization:'Bearer '+k}:{})}});
    if(!a.ok) throw 0;
    return (await a.text()).split('\\n').some(z=>z.trim()=='an');
  };
  try{ // eben umgeschaltet, aber die Seite ist noch nicht neu gebaut
    const m=JSON.parse(localStorage.getItem('bildersuche'));
    if(m&&m.zeit>+b.dataset.bau){
      an=fertig=m.an;
      if(m.offen) echt(key()).then(x=>{if(!laeuft){an=fertig=x;merk(x,0);zeig();}}).catch(()=>{});
    }
  }catch(e){}
  zeig();
  b.onclick=async()=>{
    const k=key();
    if(!k) return zeig('Dafür fehlt der Schlüssel. Bitte einmal im Reiter eBay auf „Ruhe“ oder „Produkt“ tippen und ihn einsetzen.');
    an=!an;merk(an,1);zeig();
    if(laeuft) return;
    laeuft=true;
    while(an!=fertig){
      const ziel=an;
      let code=0, ok=false;
      try{code=(await fetch(REPO+'actions/workflows/bildersuche.yml/dispatches',{method:'POST',keepalive:true,
        headers:{Accept:'application/vnd.github+json',Authorization:'Bearer '+k},body:JSON.stringify({ref:'main',inputs:{stand:ziel?'an':'aus'}})})).status;}catch(e){}
      for(let i=0;(code==204||code==200)&&i<24&&!ok;i++){
        await new Promise(f=>setTimeout(f,2500));
        try{ok=await echt(k)==ziel;}catch(e){}
      }
      if(ok) fertig=ziel;
      else{
        an=fertig;merk(an,0);laeuft=false;
        return zeig(code==401?'Der Schlüssel ist abgelaufen. Bitte im Reiter eBay neu einsetzen.':'Nicht gespeichert. Bitte gleich nochmal versuchen.');
      }
    }
    merk(an,0);laeuft=false;zeig();
  };
})();

// Läuft alles? Fragt GitHub nach den letzten Läufen und den Schlüsseln
const API='https://api.github.com/repos/MertkanBln/', LAEUFE='https://github.com/MertkanBln/ebay-melder/actions/workflows/';
const TOKEN='https://github.com/settings/personal-access-tokens', RANG={gut:0,grau:0,gelb:1,rot:2};
const hole=k=>{try{return localStorage.getItem(k)}catch(e){return null}};
const vor=ms=>{const m=Math.max(0,Math.round(ms/60000));return m<1?'gerade eben':m<60?'vor '+m+(m==1?' Minute':' Minuten'):m<2880?'vor '+Math.round(m/60)+(Math.round(m/60)==1?' Stunde':' Stunden'):'vor '+Math.round(m/1440)+' Tagen';};
const datum=d=>d.toLocaleDateString('de-DE',{day:'2-digit',month:'2-digit',year:'numeric'});
const frage=(url,key)=>fetch(url,{cache:'no-store',headers:{Accept:'application/vnd.github+json',...(key?{Authorization:'Bearer '+key}:{})}});
const bis=(d,name)=>{
  const t=Math.floor((d-Date.now())/864e5);
  return t<0?['rot','Seit '+datum(d)+' abgelaufen',TOKEN,'Erneuern']:t<30?['gelb','Läuft in '+t+(t==1?' Tag':' Tagen')+' ab ('+datum(d)+')',TOKEN,'Erneuern']:['gut','Gültig bis '+datum(d)];
};
async function schluessel(ablage,ordner,fehlt){
  const k=hole(ablage);
  if(!k) return ['grau',fehlt];
  const a=await frage(API+ordner,k);
  if(a.status==401) return ['rot','Ungültig oder abgelaufen',TOKEN,'Erneuern'];
  if(a.status==403||a.status==404) return ['rot','Kein Zugriff auf '+ordner,TOKEN,'Ansehen'];
  if(!a.ok) throw 0;
  if(ordner=='meine-sammlung'&&(await a.json()).private!==true) return ['rot','Der Ordner ist öffentlich! Bitte auf Private stellen.','https://github.com/MertkanBln/meine-sammlung/settings','Ändern'];
  const d=new Date((a.headers.get('github-authentication-token-expiration')||'').replace(' UTC','Z').replace(/^(\\S+) (\\S+)/,'$1T$2').replace(/ ([+-]\\d\\d):?(\\d\\d)$/,'$1:$2'));
  return isNaN(d)?['gut','Funktioniert']:bis(d);
}
const PRUEFUNGEN=[
  ['Wächter',async()=>{
    const s=await version();
    if(s.w===undefined) return ['grau','Nicht eingerichtet, der Melder prüft alle 5 Minuten'];
    // so frisch wie der letzte Bau der Webseite
    const luecke=s.v-s.w;
    if(!s.w||luecke>s.wt*60+600) return ['gelb','Meldet sich nicht, der Melder übernimmt','https://dash.cloudflare.com/?to=/:account/workers/services/view/dealbaer-waechter/production','Ansehen'];
    return ['gut',(s.wt==1?'Schaut jede Minute':'Schaut alle '+s.wt+' Minuten')+' · bestätigt '+vor(Date.now()-s.w*1000)];
  }],
  ['Push-Suche (Reserve)',async()=>{
    const a=await frage(API+'ebay-melder/actions/workflows/melder.yml/runs?per_page=10',hole('appkey'));
    if(!a.ok) throw 0;
    const l=(await a.json()).workflow_runs, ok=l.find(x=>x.conclusion=='success'), fertig=l.find(x=>x.status=='completed');
    if(!ok) return ['rot','Die letzten Läufe sind fehlgeschlagen',LAEUFE+'melder.yml','Ansehen'];
    const t=Date.now()-Date.parse(ok.updated_at);
    return t>108e5?['rot','Zuletzt erfolgreich '+vor(t),LAEUFE+'melder.yml','Ansehen']
      :t>24e5||fertig!=ok?['gelb','Zuletzt erfolgreich '+vor(t),LAEUFE+'melder.yml','Ansehen']:['gut','Zuletzt '+vor(t)];
  }],
  ['Webseite',async()=>{
    const t=Date.now()-(await version()).v*1000, x='Aktualisiert '+vor(t);
    return t>432e5?['rot',x,LAEUFE+'uebersicht.yml','Ansehen']:t>108e5?['gelb',x,LAEUFE+'uebersicht.yml','Ansehen']:['gut',x];
  }],
  ['Cardmarket-Preise',async()=>{
    const p=(await version()).p;
    if(!p) return ['gelb','Noch keine Preise geladen',LAEUFE+'uebersicht.yml','Ansehen'];
    const d=new Date(p+'T12:00:00'), t=(Date.now()-d)/864e5;
    return [t>3?'gelb':'gut','Vom '+datum(d)];
  }],
  ['Neue Sets und Vorbestellungen',async()=>{
    const p=(await version()).n;
    if(!p) return ['grau','Noch nichts geprüft'];
    const d=new Date(p+'T12:00:00'), t=(Date.now()-d)/864e5;
    return [t>4?'gelb':'gut','Zuletzt geprüft am '+datum(d)];
  }],
  ['Sammlung, Herzen und Häkchen',()=>schluessel('sammlungkey','meine-sammlung','Auf diesem Gerät nicht eingerichtet')],
  ['Schlüssel melder-app',()=>schluessel('appkey','ebay-melder','Auf diesem Gerät nicht eingesetzt')],
  ['Schlüssel melder-wecker',async()=>bis(new Date('WECKER_BIS'))]
];
let v=null, laeuft=false;
const version=()=>v||(v=fetch('version.json?t='+Date.now(),{cache:'no-store'}).then(a=>{if(!a.ok) throw 0;return a.json();}));
function punkt(stufe){
  let p=$('mn').querySelector('.pk');
  if(stufe=='gut'){if(p) p.remove();return;}
  if(!p){p=document.createElement('i');$('mn').append(p);}
  p.className='pk '+stufe;
}
async function pruefeAlles(){
  if(laeuft) return;
  laeuft=true;v=null;
  const klein=$('mc').querySelector('small');
  klein.textContent='Wird geprüft …';
  const l=await Promise.all(PRUEFUNGEN.map(async([name,f])=>{
    try{return [name,...await f()];}catch(e){return [name,'grau','Gerade nicht prüfbar'];}
  }));
  const max=Math.max(...l.map(x=>RANG[x[1]])), n=l.filter(x=>RANG[x[1]]).length, unklar=l.filter(x=>x[2]=='Gerade nicht prüfbar').length;
  const stufe=max==2?'rot':max==1?'gelb':unklar>2?'grau':'gut';
  const text=stufe=='gut'?'Alles läuft':stufe=='grau'?'Gerade keine Verbindung':n==1?'1 Punkt braucht dich':n+' Punkte brauchen dich';
  klein.textContent=text;
  $('mc').querySelector('.pk').className='pk '+stufe;
  $('mg').textContent=(stufe=='gut'?'✅ ':stufe=='rot'?'🚨 ':stufe=='gelb'?'⚠️ ':'')+text;
  $('ml').replaceChildren(...l.map(([name,st,info,link,wort])=>{
    const z=document.createElement('div'), p=document.createElement('i'), d=document.createElement('div'), s=document.createElement('small');
    z.className='ch';p.className='pk '+st;d.textContent=name;s.textContent=info;d.append(s);z.append(p,d);
    if(link){const a=document.createElement('a');a.href=link;a.target='_blank';a.rel='noopener';a.textContent=wort;z.append(a);}
    return z;
  }));
  if(stufe!='grau'){
    punkt(stufe);
    try{localStorage.setItem('check',JSON.stringify({stufe,zeit:Date.now()}));}catch(e){}
  }
  laeuft=false;
}
$('mc').onclick=()=>{$('m1').hidden=true;$('m2').hidden=false;$('ms').scrollTop=0;};
$('mz').onclick=()=>{$('m2').hidden=true;$('m1').hidden=false;};
// höchstens einmal pro Stunde still im Hintergrund prüfen
try{
  const c=JSON.parse(hole('check')||'null');
  if(c) punkt(c.stufe);
  if(!c||Date.now()-c.zeit>36e5) setTimeout(pruefeAlles,2500);
}catch(e){}
})()""".replace("WECKER_BIS", WECKER_BIS).replace("GRIFFSYMBOL", zeichen("M5 9h14M5 15h14")) + "</script><script>" + """(()=>{
// Herzen und Amazon-Häkchen im privaten Ordner sichern (Schlüssel melder-sammlung)
const ORT='https://api.github.com/repos/MertkanBln/meine-sammlung', DATEI=ORT+'/contents/merkliste.json';
const lies=k=>{try{return JSON.parse(localStorage.getItem(k)||'null')}catch(e){return null}};
const leg=(k,v)=>{try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}};
const paar=x=>Array.isArray(x)&&(x[0]===0||x[0]===1)&&Number.isFinite(x[1]);
const sauber=m=>{const r={h:{},a:{}};['h','a'].forEach(t=>Object.entries(m&&m[t]||{}).forEach(([k,x])=>{if(paar(x)) r[t][k]=x;}));return r;};
// Was hat sich hier seit dem letzten Mal geändert?
function lokal(){
  const alt=lies('merk'), m=sauber(alt), jetzt=alt?Date.now():1, h=new Set(lies('herz')||[]), a=lies('pkm-einladungen');
  h.forEach(i=>{if(!m.h[i]||!m.h[i][0]) m.h[i]=[1,jetzt];});
  Object.keys(m.h).forEach(i=>{if(m.h[i][0]&&!h.has(i)) m.h[i]=[0,jetzt];});
  const erst=!alt||!Object.keys(m.a).length;
  if(a) new Set([...Object.keys(a),...Object.keys(m.a)]).forEach(i=>{
    if(i=='_alle') return;
    const v=a[i]?1:0, c=m.a[i];
    if(!c) m.a[i]=[v,erst?v?0:1:jetzt]; else if(c[0]!=v) m.a[i]=[v,jetzt];
  });
  leg('merk',m);
  return m;
}
function mische(x,y){
  const m=sauber(x);
  ['h','a'].forEach(t=>Object.entries(y[t]).forEach(([k,p])=>{const c=m[t][k];if(!c||p[1]>c[1]||p[1]==c[1]&&p[0]>c[0]) m[t][k]=p;}));
  return m;
}
const gleich=(x,y)=>{const f=m=>JSON.stringify(['h','a'].map(t=>Object.entries(m[t]).sort((p,q)=>p[0]<q[0]?-1:1)));return f(x)==f(y);};
function zurueck(m){
  const alt=lies('herz')||[], an=Object.keys(m.h).filter(i=>m.h[i][0]), neu=alt.filter(i=>an.includes(i)).concat(an.filter(i=>!alt.includes(i)));
  if(JSON.stringify(alt)!=JSON.stringify(neu)){
    leg('herz',neu);
    try{herz=neu;herzen();zeigen();}catch(e){}
  }
  if(Object.keys(m.a).length){
    const a=lies('pkm-einladungen')||{}, b={...a,_alle:true};
    Object.entries(m.a).forEach(([i,p])=>{b[i]=!!p[0];});
    if(JSON.stringify(a)!=JSON.stringify(b)){
      leg('pkm-einladungen',b);
      if(document.getElementById('sets')) try{Object.assign(d,b);draw();}catch(e){}
    }
  }
  leg('merk',m);
}
let laeuft=false, nochmal=false, privat=false, uhr=0;
async function sichern(){
  let key=null;
  try{key=localStorage.getItem('sammlungkey');}catch(e){}
  if(!key) return;
  if(laeuft){nochmal=true;return;}
  laeuft=true;
  const ruf=(u,o)=>fetch(u,{cache:'no-store',...o,headers:{Authorization:'Bearer '+key,Accept:'application/vnd.github+json'}});
  try{
    for(let i=0;i<4;i++){
      if(i) await new Promise(f=>setTimeout(f,800*i));
      const g=await ruf(DATEI+'?t='+Date.now());
      let fern=sauber({}), sha;
      if(g.ok){
        const j=await g.json();
        sha=j.sha;fern=sauber(JSON.parse(atob(j.content.replace(/\\s/g,''))));
      }else if(g.status!=404) break;
      const m=mische(lokal(),fern);
      zurueck(m);
      if(gleich(m,fern)) break;
      if(!privat){
        const o=await ruf(ORT);
        if(!o.ok||(await o.json()).private!==true) break;
        privat=true;
      }
      const p=await ruf(DATEI,{method:'PUT',body:JSON.stringify({message:'Merkliste',content:btoa(JSON.stringify(m)),sha})});
      if(p.ok||p.status!=409&&p.status!=422) break;
    }
  }catch(e){}
  laeuft=false;
  if(nochmal){nochmal=false;sichern();}
}
setTimeout(sichern,1200);
document.addEventListener('click',()=>{clearTimeout(uhr);uhr=setTimeout(()=>{
  const v=JSON.stringify(lies('merk'));
  if(JSON.stringify(lokal())!=v) sichern();
},2500);});
document.addEventListener('visibilitychange',()=>{if(!document.hidden) sichern();});
})()</script>"""
)
MENUE = MENUE.replace("BILDAN", str(int(fotosuche.an()))).replace("BILDBAU", str(BAU))
KOPFZEILEN += f"<style>{MENUE_CSS}</style>"
# Amazon behält sein eigenes buntes Design
KOPF_FEST = "<script>window.festesDesign='#0c0c14'</script>"
AUSSEHEN = f"<script>{AUSSEHEN_JS}</script>"


def reiter(aktiv):
    links = "".join(
        f"<a href='{ziel}?v={BAU}' data-n='{text}'"
        + (" class='an' aria-current='page'" if ziel == aktiv else "")
        + (f" aria-label='{text}'>{zeichen('M4 11l8-7l8 7v9h-5v-6h-6v6H4z', 21)}</a>" if text == "Heute" else f">{text}</a>")
        for ziel, text, _ in REITER
    )
    return (f"<div class='kopf'><button id='mn' type='button' aria-label='Einstellungen'>"
            f"{zeichen('M4 7h16M4 12h16M4 17h16')}</button><div class='tabs'>{links}</div></div>"
            f"<script>{REIHE_JS}</script>")


def push_status():
    """Zeigt auf der Seite, wann die Push-Suche zuletzt lief"""
    try:
        with open("gesehen.json") as f:
            lauf = json.load(f).get("lauf")
    except (OSError, ValueError, AttributeError):
        lauf = None
    if not lauf:
        return ""
    zeit = datetime.fromtimestamp(lauf, ZoneInfo("Europe/Berlin"))
    if time.time() - lauf > 12 * 3600:
        return (f"<div class='alarm'>⚠️ Push-Suche läuft seit "
                f"{zeit:%d.%m., %H:%M} Uhr nicht mehr</div>")
    return ""


def guenstigstes(angebote):
    """Günstigster Sofort-Kauf aus der EU mit bekanntem Versand"""
    werte = []
    for a in angebote.values():
        porto = versand(a)
        land = (a.get("itemLocation") or {}).get("country", "")
        if ("AUCTION" in a.get("buyingOptions", []) or porto is None
                or land not in EU or not a.get("price") or mit_auswahl(a) or not ist_neu(a)
                or any(re.search(m, a["title"], re.IGNORECASE) for m in AUSBLENDEN)):
            continue
        werte.append((float(a["price"]["value"]) + porto, a["itemId"]))
    return min(werte)[1] if len(werte) > 1 else None


def cardmarket_knoepfe(name):
    link = cardmarket.get(name, "").split("?")[0]
    if "cardmarket.com/" not in link:
        wort = re.sub(r"pok[eé]mon", "", name, flags=re.IGNORECASE)
        wort = wort.replace("Kollektion", "Collection").split("/")[-1].strip()
        ziel = ("https://www.cardmarket.com/de/Pokemon/Products/Search?searchString="
                + urllib.parse.quote_plus(wort))
        return (f"<div class='cm'><a href='{html.escape(ziel)}' target='_blank' "
                "rel='noopener'>🔎 Auf Cardmarket suchen</a></div>")
    link = html.escape(link)
    return (
        f"<div class='cm'><a href='{link}?sellerCountry=7&amp;language=3' "
        "target='_blank' rel='noopener'>Cardmarket 🇩🇪</a>"
        f"<a href='{link}?language=3' target='_blank' rel='noopener'>"
        "Cardmarket 🌍</a></div>"
    )


seite = [
    "<!doctype html><html lang='de'><meta charset='utf-8'>",
    "<meta name='robots' content='noindex'>",
    "<meta name='viewport' content='width=device-width, initial-scale=1'>",
    # vom Startbildschirm geöffnet: einmal mit "Heute" beginnen, danach bleibt jeder Reiter frei wählbar
    "<script>try{if(navigator.standalone&&!sessionStorage.getItem('gestartet')&&!location.hash&&!location.search.includes('suche='))"
    "{sessionStorage.setItem('gestartet','1');location.replace('heute.html');}}catch(e){}</script>"
    if os.path.exists("heute.html") else "",
    f"<title>{NAME}</title><style>{farbig(CSS)}</style>{KOPFZEILEN}{AUSSEHEN}",
    reiter("./"),
    ("<div class='marke'><img src='symbol.png' alt=''><div>" if SYMBOL else "<div><div>")
    + f"<h1>{NAME}</h1>",
    f"<div class='stand'>Stand: {jetzt}</div></div></div><div class='stand kn2'>",
    ruhe_knopf(),
    "<button id='np'>＋ Produkt</button></div>",
    "<div id='nm' role='status' hidden></div>",
    push_status(),
    "<div id='eb' hidden></div>",
    "<div class='fz'><label class='in'>" + zeichen("M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13M15.5 15.5L21 21", 20)
    + "<input id='q' type='search' placeholder='Suchen' aria-label='Angebote durchsuchen'></label>"
    "<button id='fb' type='button' aria-haspopup='dialog'>"
    + zeichen("M4 7h9M19 7h1M4 17h1M11 17h9M13.4 7a2.6 2.6 0 1 0 5.2 0a2.6 2.6 0 1 0-5.2 0"
              "M5.4 17a2.6 2.6 0 1 0 5.2 0a2.6 2.6 0 1 0-5.2 0", 20)
    + "Filter<i id='fn' hidden></i></button></div>",
    "<div class='reihe'>",
    "<button class='an' data-g='alle'>Alle Produkte</button>",
]
for i, name in enumerate(gruppen):
    seite.append(f"<button data-g='{i}'>{html.escape(name)}</button>")
seite += [
    "</div><div id='fa' hidden></div>",
]
for i, (name, angebote) in enumerate(gruppen.items()):
    seite.append(f"<section data-g='{i}'>")
    seite.append(f"<h2>{html.escape(name)} · <b>{len(angebote)}</b></h2>")
    if name == TIPP_NAME:
        schwer = sum(tipp.gross(a["_fehler"]) for a in angebote.values())
        leicht = len(angebote) - schwer
        angebote = dict(sorted(angebote.items(), key=lambda x: not tipp.gross(x[1]['_fehler'])))
        seite.append("<p class='hin'>Hier hat sich der Verkäufer vertippt. Je größer der Fehler, "
                     "desto weniger Leute finden das Angebot.</p>")
        if schwer and leicht:
            seite.append("<div class='fw' id='fw' role='group' aria-label='Größe des Fehlers'>"
                         "<button type='button' data-v='' aria-pressed='true'>Alle</button>"
                         f"<button type='button' data-v='gross' aria-pressed='false'>Großer Fehler · {schwer}</button>"
                         f"<button type='button' data-v='klein' aria-pressed='false'>Kleiner Fehler · {leicht}</button></div>")
    else:
        seite.append(cardmarket_knoepfe(name))
    seite.append("<div class='gitter'>")
    bestes = guenstigstes(angebote)
    seite += [karte(a, a["itemId"] == bestes) for a in angebote.values()]
    seite.append("</div>")
    if AEHNLICH.get(name):
        # ohne Auktions-Erinnerung, dafür gibt es hier keine Kalender-Dateien
        weitere = [re.sub("<div class='w'></div>", lambda _: "<div class='kn'><a href='" + html.escape(a.get("itemWebUrl", ""))
                          + "'>🛒 Ansehen</a></div>", karte(a)).replace("<span class='tipp foto'>Per Bild</span>", "")
                   for a in AEHNLICH[name].values()]
        seite.append("<details class='af'><summary>" + zeichen("M4 8h3l2-3h6l2 3h3v11H4zM12 10a3.4 3.4 0 1 0 0 6.8a3.4 3.4 0 1 0 0-6.8", 22)
                     + f"Ähnliche Fotos<b>{len(weitere)}</b></summary><p>Hier passt nur das Foto, der Titel nicht. "
                     "Bitte selbst prüfen, dafür klingelt dein Handy nicht.</p><div class='gitter'>" + "".join(weitere) + "</div></details>")
    seite.append("</section>")
ZEITEN = [
    (5, "5 Minuten"), (10, "10 Minuten"), (15, "15 Minuten"),
    (30, "30 Minuten"), (45, "45 Minuten"), (60, "60 Minuten"),
    (90, "1,5 Stunden"), (120, "2 Stunden"), (180, "3 Stunden"),
    (360, "6 Stunden"), (720, "12 Stunden"), (1440, "1 Tag"),
    (2880, "2 Tage"),
]
SCHNELL = (10, 30, 60)
seite.append("<div id='leer' hidden><p>Keine passenden Angebote.</p>"
             "<button type='button' id='lz'>Filter zurücksetzen</button></div>")
seite += [
    f"<details class='weg'><summary>Nicht mehr online · <b>{len(weg)}</b></summary>",
    "<p>Verkauft, beendet oder gelöscht. Antippen zeigt bei eBay, was es war.</p>",
]
for name in dict.fromkeys(w[0] for w in weg.values()):
    seite.append(f"<h3>{html.escape(name)}</h3>")
    liste = [(w[1], n) for n, w in weg.items() if w[0] == name]
    for datum, n in sorted(liste, reverse=True):
        tag = datetime.fromisoformat(datum).strftime("%d.%m.%Y")
        seite.append(
            f"<a href='https://www.ebay.de/itm/{html.escape(n)}'>"
            f"Artikel {html.escape(n)}<span>{tag}</span></a>"
        )
seite.append("</details>")


def filter_gruppe(name, titel, werte):
    """Eine Zeile Auswahlknöpfe im Filter-Fenster"""
    knoepfe = "".join(f"<button type='button' data-v='{w}'>{t}</button>" for w, t in werte)
    return f"<h4>{titel}</h4><div class='fg' role='group' aria-label='{titel}' data-f='{name}'>{knoepfe}</div>"


seite.append(
    "<div id='fo' hidden></div><div id='fs' role='dialog' aria-labelledby='ft' hidden>"
    "<div class='fk'><h3 id='ft'>Filter</h3><button type='button' id='zr'>Zurücksetzen</button></div>"
    + filter_gruppe("s", "Sortieren", [("neu", "Neueste"), ("bald", "Endet bald"), ("billig", "Günstigste"),
                                       ("teuer", "Teuerste"), ("cm", "Cardmarket-Vorteil")])
    + filter_gruppe("art", "Angebot", [("alle", "Alles"), ("sofort", "Sofort-Kauf"), ("auktion", "Auktion"),
                                       ("herz", "Gemerkt"), ("aus", "Ausgeblendet")])
    + filter_gruppe("sp", "Sprache", [("", "Alle"), ("de", "Deutsch"), ("en", "Englisch"), ("x", "Unklar")])
    + filter_gruppe("la", "Land", [("", "Alle"), ("de", "Deutschland"), ("de eu", "EU"),
                                   ("welt", "Außerhalb der EU")])
    + "<h4>Preis</h4><div class='zwei'>"
    "<input id='pv' inputmode='decimal' enterkeyhint='done' placeholder='von €' aria-label='Preis von'>"
    "<input id='pb' inputmode='decimal' enterkeyhint='done' placeholder='bis €' aria-label='Preis bis'></div>"
    "<button type='button' id='fl'></button></div>")
seite.append(
    "<div id='bd' hidden></div><div id='bb' role='dialog' hidden><div id='b1'>"
    "<h3>Wann erinnern?</h3><p id='bn'></p><div id='bz'>"
)
seite += [f"<a data-m='{m}'>{t} vorher</a>" for m, t in ZEITEN if m in SCHNELL]
seite.append("</div><select id='bs'><option value=''>Andere Zeit …</option>")
seite += [
    f"<option value='{m}'>{t} vorher</option>"
    for m, t in ZEITEN if m not in SCHNELL
]
seite.append(
    "</select><a id='bl' hidden></a>"
    "<p id='bh'>Neue Zeit gewählt? Dann den alten Termin im Kalender löschen, "
    "sonst klingelt es zweimal.</p>"
    "<button id='bo'>Erinnerung ausschalten</button>"
    "<button id='bx'>Abbrechen</button></div>"
    "<div id='b2' hidden><h3>Noch ein Schritt</h3>"
    "<p>Öffne deinen Kalender, tippe auf den Termin „Auktion endet“ und dann auf "
    "„Ereignis löschen“. Erst danach klingelt es nicht mehr.</p>"
    "<button id='by'>Verstanden</button></div>"
    "<div id='b3' hidden><h3>Einmalig: dein Schlüssel</h3>"
    "<p>Setz einmal „melder-app“ ein, damit der DealBär Änderungen speichern "
    "darf. Er bleibt nur auf diesem Gerät.</p>"
    "<input id='sk' type='password' placeholder='github_pat_…' autocomplete='off' "
    "aria-label='GitHub-Schlüssel'><p id='sm'></p>"
    "<button id='ss'>Speichern</button><button id='sx'>Abbrechen</button></div>"
    "<div id='b5' hidden><h3>Wonach soll ich suchen?</h3>"
    "<form id='pf' autocomplete='off'><input id='pn' maxlength='80' enterkeyhint='done' "
    "placeholder='z. B. Karmesin Purpur Display' aria-label='Neue Suche'>"
    "<p class='tip'>Kurz halten: Gefunden wird nur, was alle Wörter im Titel hat.</p>"
    "<button id='ps'>Hinzufügen</button></form><p id='pm' role='status' hidden></p>"
    "<h4>Meine Suchen</h4><p class='tip'>Wähle, wofür dein Handy klingeln soll. "
    "🔥 heißt: Sofort-Kauf, mindestens 20 % unter Cardmarket.</p><div id='pl'></div><button id='px'>Schließen</button></div>"
    "<div id='b4' hidden><h3>🌙 Ruhe von wann bis wann?</h3>"
    "<p>In dieser Zeit kommen keine einzelnen Nachrichten, danach eine "
    "Zusammenfassung.</p><div class='uz'><label>Von<select id='zv'></select>"
    "</label><label>Bis<select id='zb'></select></label></div><p id='zm'></p>"
    "<button id='zs'>Speichern und einschalten</button>"
    "<button id='zx'>Abbrechen</button></div></div>"
)
seite.append(f"<script>{JS}</script>{MENUE}")

os.makedirs("_site", exist_ok=True)
if SYMBOL:
    shutil.copy("symbol.png", "_site/symbol.png")
for ziel, _, datei in REITER:
    if datei:
        with open(datei, encoding="utf-8") as f:
            inhalt = f.read()
        inhalt = re.sub(r'<div class="tabs">.*?</div>', lambda _: reiter(ziel),
                        inhalt, count=1, flags=re.DOTALL)
        fest = datei == "amazon.html"
        if not fest:
            inhalt = re.sub(r"<style>(.*?)</style>", lambda m: f"<style>{farbig(m[1])}</style>",
                            inhalt, count=1, flags=re.DOTALL)
            for farbe, (name, _, _) in FARBEN.items():  # Linien der Kurve
                ziel_farbe = "ku" if name == "gt" else name
                inhalt = inhalt.replace(f'stroke="{farbe}"', f'style="stroke:var(--d{ziel_farbe})"')
        inhalt = inhalt.replace("</head>", KOPFZEILEN + (KOPF_FEST if fest else "") + AUSSEHEN
                                + "</head>", 1)
        inhalt = inhalt.replace("</body>", MENUE + "</body>", 1)
        if fest:
            daten = json.dumps(ebay_vergleich(inhalt)).replace("<", chr(92) + "u003c")
            inhalt = inhalt.replace("</head>", f"<script>window.CMI={json.dumps(AMAZON)};"
                                    f"window.EB={daten};window.EBZ={VERGLEICH[2] or BAU}</script></head>", 1)
        with open("_site/" + datei, "w", encoding="utf-8") as f:
            f.write(inhalt)
with open("_site/index.html", "w", encoding="utf-8") as f:
    f.write("\n".join(seite))
WACHE = waechter_stand()
with open("_site/version.json", "w", encoding="utf-8") as f:
    json.dump({"v": BAU, "p": (preise or {}).get("stand", ""),
               "n": neuheiten.lade_vorbestellungen()[1], **WACHE}, f)
with open("_site/stand.json", "w", encoding="utf-8") as f:
    json.dump(stand, f)

if preise:
    with open("_site/preise.json", "w", encoding="utf-8") as f:
        json.dump(preise, f, ensure_ascii=False, separators=(",", ":"))
    print("Cardmarket-Preise:", len(preise["p"]), "Produkte, Stand", preise["stand"])
    # Regeln für den Wächter bei Cloudflare, damit Push und Seite immer gleich rechnen
    with open("_site/waechter.json", "w", encoding="utf-8") as f:
        json.dump({
            "sets": gemeinsam.SETS, "figuren": gemeinsam.FIGUREN, "reihen": gemeinsam.REIHEN,
            "fuell": sorted(gemeinsam.FUELL), "unsicher": gemeinsam.UNSICHER.pattern, "deal": gemeinsam.DEAL,
            "ausblenden": AUSBLENDEN, "laender": lade_wert("LAENDER", {}),
            "namen": {n: p[2] for n, p in namen_liste(preise).items()
                      if re.search(r" (booster box|elite trainer box)( 18 boosters)?$|knock out collection|^galar partners tin", n)},
        }, f, ensure_ascii=False, separators=(",", ":"))

# --- Kalender-Dateien für die Erinnerungen an Auktionen ---
def kalender_text(text):
    for zeichen in ("\\", ";", ","):
        text = text.replace(zeichen, "\\" + zeichen)
    return " ".join(text.split())


def falten(zeile):
    teile, rest = [], ""
    for zeichen in zeile:
        if len((rest + zeichen).encode()) > 73:
            teile.append(rest)
            rest = ""
        rest += zeichen
    return "\r\n ".join(teile + [rest])


os.makedirs("_site/kalender", exist_ok=True)
jetzt_utc = datetime.now(timezone.utc)
for angebote in gruppen.values():
    for a in angebote.values():
        if "AUCTION" not in a.get("buyingOptions", []) or not a.get("itemEndDate"):
            continue
        ende = datetime.fromisoformat(a["itemEndDate"].replace("Z", "+00:00"))
        ende = ende.astimezone(timezone.utc)
        n = nummer(a["itemId"])
        titel = kalender_text(a["title"])
        for minuten, _ in ZEITEN:
            zeilen = [
                "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ebay-melder//DE",
                "METHOD:PUBLISH", "BEGIN:VEVENT",
                f"UID:{n}-{minuten}@ebay-melder",
                f"DTSTAMP:{jetzt_utc:%Y%m%dT%H%M%SZ}",
                f"DTSTART:{ende:%Y%m%dT%H%M%SZ}",
                f"DTEND:{ende + timedelta(minutes=5):%Y%m%dT%H%M%SZ}",
                f"SUMMARY:⏰ Auktion endet: {titel}",
                f"URL:https://www.ebay.de/itm/{n}",
                f"DESCRIPTION:https://www.ebay.de/itm/{n}",
                "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{titel}",
                f"TRIGGER:-PT{minuten}M", "END:VALARM", "END:VEVENT",
                "END:VCALENDAR",
            ]
            with open(f"_site/kalender/{n}-{minuten}.ics", "w",
                      encoding="utf-8", newline="") as f:
                f.write("\r\n".join(map(falten, zeilen)) + "\r\n")

# --- Reiter Markt: Trends und Termine ---
if os.path.exists("_site/markt.html"):
    markt_daten = markt.baue(preise, abruf, SEITE, kalender_text, falten)
    daten = json.dumps(markt_daten, separators=(",", ":")).replace("<", chr(92) + "u003c")
    billig = None
    if preise:
        try:
            billig = guenstig.baue(preise, abruf, SEITE, suche_guenstig if TEMPO else None, TEMPO,
                          *VERGLEICH)
        except Exception as fehler:
            print("Günstig übersprungen:", repr(fehler)[:200])
    with open("_site/markt.html", encoding="utf-8") as f:
        inhalt = f.read()
    with open("_site/markt.html", "w", encoding="utf-8") as f:
        f.write(inhalt.replace("</head>", f"<script>window.MARKT={daten};window.BAUNR={BAU}</script></head>", 1))

# --- Startseite Heute ---
def heute_daten():
    """Beste Deals, neue Angebote, Auktionen, Preissprünge und Termine auf einen Blick"""
    trend = {p[0]: p[2] / 100 for p in (preise or {"p": []})["p"]}
    deals, neue, bald, jetzt_s = {}, [], [], datetime.now(timezone.utc)
    zeit = lambda d: datetime.fromisoformat(d.replace("Z", "+00:00"))
    for name, angebote in gruppen.items():
        frisch = []
        for a in angebote.values():
            if any(re.search(m, a["title"], re.IGNORECASE) for m in AUSBLENDEN):
                continue
            auktion, porto = "AUCTION" in a.get("buyingOptions", []), versand(a)
            preis = (a.get("currentBidPrice") if auktion else None) or a.get("price") or {}
            if preis.get("currency", "EUR") != "EUR" or not preis.get("value"):
                continue
            summe = float(preis["value"]) + (porto or 0)
            eintrag = {"n": a["title"], "g": round(summe, 2), "u": a.get("itemWebUrl", ""),
                       "f": (a.get("image") or {}).get("imageUrl", "")}
            if porto is not None and cm_vergleich(a, summe, auktion, porto)[3]:
                p = cm_produkt(a.get("_richtig") or a["title"], CM_NAMEN)
                deals[eintrag["u"]] = {**eintrag, "c": p[2] / 100, "s": "✏️ Tippfehler" if a.get("_fehler") else name}
            if name == TIPP_NAME:
                continue
            if a.get("itemCreationDate") and jetzt_s - zeit(a["itemCreationDate"]) < timedelta(hours=24):
                frisch.append(summe)
            if auktion and a.get("itemEndDate") and timedelta(0) < zeit(a["itemEndDate"]) - jetzt_s < timedelta(hours=24):
                bald.append({**eintrag, "e": a["itemEndDate"], "b": a.get("bidCount")})
        if frisch:
            neue.append({"n": name, "z": len(frisch), "g": round(min(frisch), 2)})
    worte = {"booster": "Booster", "bundle": "Boosterbundle", "ttb": "Top-Trainer-Box", "d18": "18er Display",
             "d36": "36er Display", "blister": "Blister", "mini": "Mini-Tin", "tin": "Tin-Box",
             "koll": "Kollektion", "upc": "Ultra-Premium"}
    for x in (billig["sets"] + billig["extra"] if billig else []):
        c = trend.get(x["nr"])
        if c and not x.get("w") and gemeinsam.ist_deal(x["g"], c) and x["g"] / c >= 0.4:
            deals.setdefault(x["u"], {"n": x["n"], "g": x["g"], "u": x["u"], "f": x["f"], "c": c, "s": worte.get(x["k"], "")})
    m = markt_daten
    sprung = lambda l: [{"n": m["p"][str(n)]["n"], "a": m["p"][str(n)]["a"], "c": m["p"][str(n)]["c"] / 100, "p": w}
                        for n, w in l[:2] if str(n) in m["p"]]
    woche = m["trends"].get("7") or {"auf": [], "ab": []}
    return {"deals": sorted(deals.values(), key=lambda x: x["g"] - x["c"])[:4],
            "neu": sorted(neue, key=lambda x: -x["z"]), "ende": sorted(bald, key=lambda x: x["e"])[:8],
            "auf": sprung(woche["auf"]), "ab": sprung(woche["ab"]),
            "termine": [{k: x[k] for k in "tfn"} for x in m["termine"] if not x["o"]][:4], "vor": neuheiten.beste(m["vor"])[:3], "zeit": BAU, **WACHE}


if os.path.exists("_site/heute.html"):
    try:
        daten = heute_daten()
        print("Startseite:", {k: len(w) if isinstance(w, list) else w for k, w in daten.items() if k != "zeit"})
    except Exception as fehler:  # die Startseite darf den Rest nie aufhalten
        print("Startseite ohne Daten:", repr(fehler)[:200])
        daten = {}
    daten = json.dumps(daten, ensure_ascii=False, separators=(",", ":")).replace("<", chr(92) + "u003c")
    with open("_site/heute.html", encoding="utf-8") as f:
        inhalt = f.read()
    with open("_site/heute.html", "w", encoding="utf-8") as f:
        f.write(inhalt.replace("</head>", f"<script>window.HEUTE={daten};window.BAUNR={BAU}</script></head>", 1))
