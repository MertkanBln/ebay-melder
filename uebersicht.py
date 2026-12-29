import ast, base64, html, json, os, re, shutil, time
import urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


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


def lade_produkte():
    """Liest produkte.txt: Name | Suchwörter | Cardmarket-Link"""
    liste, schon = [], set()
    try:
        with open("produkte.txt", encoding="utf-8-sig") as f:
            zeilen = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        zeilen = []
    for zeile in zeilen:
        teile = [t.strip() for t in zeile.split("|")]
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
        liste.append([p["idProduct"], p["name"], cent(w.get("trend")), cent(w.get("low"))])
    return guide["createdAt"][:10], liste


def preise_spiegel():
    """Dieselben Zahlen als Kopie, falls die Originaldatei nicht erreichbar ist"""
    namen, guide = abruf(SPIEGEL + "products.json"), abruf(SPIEGEL + "latest.json")
    werte = {w[0]: w for w in guide["rows"]}
    liste = [[p[0], p[1], cent(werte.get(p[0], [0] * 3)[2]), cent(werte.get(p[0], [0] * 3)[1])]
             for p in namen["rows"] if p[3] != 51]  # 51 = Einzelkarten
    return guide["sourceCreatedAt"][:10], liste


def hole_preise():
    try:
        alt = abruf(f"{SEITE}preise.json?t={int(time.time())}")
        assert alt["p"] and alt["geholt"]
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


# --- Welches Cardmarket-Produkt ist ein eBay-Angebot? Im Zweifel lieber keins ---
SETS = {
    "obsidian flammen": "obsidian flames", "entwicklungen in paldea": "paldea evolved",
    "paradoxrift": "paradox rift", "paldeas schicksale": "paldean fates",
    "gewalten der zeit": "temporal forces", "maskerade im zwielicht": "twilight masquerade",
    "nebel der sagen": "shrouded fable", "stellarkrone": "stellar crown",
    "stürmische funken": "surging sparks", "prismatische entwicklungen": "prismatic evolutions",
    "reisegefährten": "journey together", "ewige rivalen": "destined rivals",
    "schwarze blitze": "black bolt", "weiße flammen": "white flare",
    "mega entwicklung": "mega evolution", "fatale flammen": "phantasmal flames",
    "clash der rebellen": "rebel clash", "flammende finsternis": "darkness ablaze",
    "farbenschock": "vivid voltage", "kampfstile": "battle styles",
    "schaurige herrschaft": "chilling reign", "drachenwandel": "evolving skies",
    "fusionsangriff": "fusion strike", "strahlende sterne": "brilliant stars",
    "astralglanz": "astral radiance", "verlorener ursprung": "lost origin",
    "silberne sturmwinde": "silver tempest", "welten im wandel": "cosmic eclipse",
    "karmesin purpur": "scarlet violet", "schwert schild": "sword shield",
    "sonne mond": "sun moon",
}
REIHEN = ("scarlet violet", "sword shield", "sun moon")
FIGUREN = {"simsala": "alakazam", "baojian": "chien pao", "eisenhals": "iron jugulis",
           "despotar": "tyranitar", "liberlo": "cinderace", "gortrom": "rillaboom",
           "intelleon": "inteleon"}
FUELL = set("""pokemon tcg karten sammelkarten sammelkartenspiel kartenspiel booster boosters
boosterpacks packs pack display box boosterbox er 18 18er 36 36er 1 1x sv sv01 sv1 kp01 kp1 de deu deutsch
deutsche deutsches german ger englisch english en eng neu new ovp sealed versiegelt original
originalverpackt und and mit in the x top scarlet violet sword shield sun moon trainer elite etb ttb
versand kostenlos blitzversand sofort lieferbar ungeöffnet inkl set serie series""".split())
UNSICHER = re.compile(
    r"\b([2-9]|[1-9]\d)\s?(x|×|stück|stk)\b|\bx\s?([2-9]|1\d)\b|\b(lot|konvolut|case|sammlung|"
    r"auswahl|wählen|choose|leer\w*|empty|japan\w*|jp|korean\w*|korea|chines\w*|china|thai\w*|"
    r"indones\w*|coin|münze|promo only|einzel\w*|beschädigt\w*|damaged|geöffnet\w*|opened|proxy|"
    r"acryl\w*|schutz\w*|hülle\w*|halb\w*|half)\b", re.IGNORECASE)


def wortform(text):
    text = re.sub(r"[^a-z0-9äöüß]+", " ", text.lower().replace("é", "e"))
    return f" {text.strip()} "


CM_NAMEN = {wortform(p[1]).strip(): p for p in (preise or {"p": []})["p"]}


def cm_produkt(titel):
    if UNSICHER.search(titel):
        return None
    t = wortform(titel)
    for deutsch, englisch in {**SETS, **FIGUREN}.items():
        t = t.replace(f" {deutsch} ", f" {englisch} ")
    t = t.replace(" karmesin und purpur ", " scarlet violet ").replace(" schwert und schild ", " sword shield ")
    t = t.replace(" kollektion ", " collection ").replace(" knockout ", " knock out ")
    if " knock out " in t and " collection " in t:
        if re.search(r" 30( jahre| jahr|th| jubiläum) ", t):
            return CM_NAMEN.get("30th celebration knock out collection")
        treffer = [p for n, p in CM_NAMEN.items() if " knock out collection " in f" {n} "
                   and "version" not in n and "coin" not in n
                   and f" {n.split('collection ', 1)[-1]} " in t]
        return treffer[0] if len(treffer) == 1 else None
    for figur in ("cinderace", "rillaboom", "inteleon"):
        if f" {figur} " in t and " tin " in t:
            andere = [f for f in ("cinderace", "rillaboom", "inteleon") if f" {f} " in t]
            ist_v = " v " in t or " galar partners " in t or " galar partner " in t
            return CM_NAMEN.get(f"galar partners tin {figur} v tin") if ist_v and len(andere) == 1 else None
    display = " display " in t or " booster box " in t or " boosterbox " in t
    trainer = " trainer box " in t or " etb " in t or " ttb " in t
    if display == trainer:  # keins von beiden oder beides zusammen
        return None
    ende = " booster box" if display else " elite trainer box"
    funde = [n[:-len(ende)] for n in CM_NAMEN if n.endswith(ende) and f" {n[:-len(ende)]} " in t]
    genau = [n for n in funde if n not in REIHEN]
    if len(genau) > 1:
        genau = [n for n in genau if not any(n != m and n in m for m in genau)]
    if len(genau) == 1:
        name = genau[0]
    elif not genau and len(funde) == 1 and not set(t.split()) - FUELL:
        name = funde[0]  # Grundset nur, wenn kein unbekanntes Wort im Titel steht
    else:
        return None
    if trainer:
        return CM_NAMEN.get(name + ende)
    klein = re.search(r" (18|18er) ", t)
    gross = re.search(r" (36|36er) ", t)
    if bool(klein) == bool(gross):  # Größe steht nicht (eindeutig) im Titel
        return None
    return CM_NAMEN.get(name + ende + (" 18 boosters" if klein else ""))


def cm_vergleich(a, gesamt, auktion, porto):
    """Zeile für die Karte und Ersparnis in Prozent"""
    p = cm_produkt(a["title"])
    if not p:
        return "", "", ""
    wert = p[2] / 100
    weniger = wert - gesamt
    if not auktion and not 0.4 < gesamt / wert < 4:
        return "", "", ""  # passt nicht zusammen, vermutlich etwas anderes
    zeile = f"<div class='cv'>Cardmarket {in_euro(wert)}"
    if porto is None:
        return zeile + "</div>", "", in_euro(wert)
    if auktion:
        zusatz = (f"<b class='mi'>{in_euro(weniger)} darunter</b>" if weniger > 0
                  else "<b>schon darüber</b>")
    elif abs(weniger) < wert * 0.03:
        zusatz = "<b>etwa gleich</b>"
    elif weniger > 0:
        zusatz = f"<b class='gu'>{in_euro(weniger)} günstiger</b>"
    else:
        zusatz = f"<b>{in_euro(-weniger)} teurer</b>"
    return zeile + zusatz + "</div>", "" if auktion else f"{weniger / wert:.3f}", in_euro(wert)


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
.best{background:#ffcb05;color:#111;
font-size:11px;font-weight:800;padding:5px 8px;border-radius:99px}
input,select{width:100%;box-sizing:border-box;padding:12px;margin-bottom:8px;
border-radius:12px;border:1px solid #2a3040;background:#171b25;color:#eef;
font-size:16px}
.reihe{display:flex;gap:8px;overflow-x:auto;margin-bottom:8px}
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
#zr{margin-bottom:8px;color:#ffcb05;border-color:#ffcb05}
#leer{color:#c9d0e0;text-align:center;padding:30px 0}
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
.pz{display:flex;align-items:center;gap:8px;padding:10px 0;border-top:1px solid #2a3040}
.pz:first-child{border-top:0}
.pz div{flex:1;min-width:0;font-size:16px;font-weight:600;line-height:1.3;overflow-wrap:anywhere}
.pz small{display:block;margin-top:2px;color:#7fd6a8;font-size:13px;font-weight:400}
.pz.zz div{color:#8b93a7}
.pz.zz small{color:#ffb74d}
#bb .pz button{flex:none;width:auto;min-width:46px;min-height:46px;margin:0;padding:0 10px;font-size:15px;color:#ffcb05}
#bb .pz .rot{color:#ff8a80}
#bb button:disabled{opacity:.5}
[hidden]{display:none!important}
"""

JS = """
const q=document.getElementById('q');
const s=document.getElementById('s');
var gebaut;
let g='alle', art='alle';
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
  if(el('sp').value&&!d.s.split(' ').includes(el('sp').value)) return false;
  if(el('la').value&&!el('la').value.split(' ').includes(d.l)) return false;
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
      if(!k.hidden) n++;
    });
    sec.querySelector('h2 b').textContent=n;
    sec.hidden = !n || g!='alle' && sec.dataset.g!=g;
    if(!sec.hidden) alle+=n;
  });
  el('leer').hidden=alle>0;
  el('zr').hidden=!(q.value||g!='alle'||art!='alle'||s.value!='neu'
    ||['sp','la','pv','pb'].some(i=>el(i).value));
  if(typeof gebaut!='undefined') bald();
}
function sortieren(){
  document.querySelectorAll('.gitter').forEach(box=>{
    [...box.children].sort((x,y)=>{
      if(s.value=='neu') return y.dataset.d.localeCompare(x.dataset.d);
      if(s.value=='bald') return (x.dataset.e||'9').localeCompare(y.dataset.e||'9');
      if(s.value=='cm') return (y.dataset.c||-9)-(x.dataset.c||-9);
      if(s.value=='billig') return x.dataset.p-y.dataset.p;
      return y.dataset.p-x.dataset.p;
    }).forEach(k=>box.appendChild(k));
  });
}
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
el('zr').onclick=()=>{
  q.value='';s.value='neu';g=art='alle';
  ['sp','la','pv','pb'].forEach(i=>el(i).value='');
  document.querySelectorAll('.reihe').forEach(r=>r.querySelectorAll('button')
    .forEach((b,i)=>b.classList.toggle('an',i==0)));
  sortieren();zeigen();
};
['sp','la'].forEach(i=>el(i).onchange=zeigen);
['pv','pb'].forEach(i=>el(i).oninput=zeigen);
document.querySelectorAll('.reihe button').forEach(b=>b.onclick=()=>{
  b.parentNode.querySelectorAll('button')
    .forEach(x=>x.classList.remove('an'));
  b.classList.add('an');
  if(b.dataset.g) g=b.dataset.g;
  else art=b.dataset.a;
  zeigen();
});
q.oninput=zeigen;
s.onchange=()=>{sortieren();zeigen();};
// NEU: alles, was beim letzten Besuch noch nicht da war (Pause ab 30 Minuten)
(()=>{
  const ids=[...document.querySelectorAll('.k')].map(k=>k.dataset.id);
  let b=null;
  try{b=JSON.parse(localStorage.getItem('besuch'))}catch(e){}
  if(!b||!Array.isArray(b.alt)) b={alt:ids,jetzt:ids};
  else if(Date.now()-b.zeit>1800000) b.alt=[...new Set(b.alt.concat(b.jetzt))].slice(-4000);
  const alt=new Set(b.alt);
  document.querySelectorAll('.k').forEach(k=>{
    if(alt.has(k.dataset.id)) return;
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
  const liste=[...document.querySelectorAll(".k[data-a='auktion']")].filter(k=>{
    const d=k.dataset, rest=Date.parse(d.e)-jetzt;
    if(d.u=='1'||!(rest>0&&rest<=86400000)||schon.has(d.id)) return false;
    schon.add(d.id);
    return true;
  }).sort((x,y)=>Date.parse(x.dataset.e)-Date.parse(y.dataset.e));
  box.hidden=!liste.length||!$('zr').hidden;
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
    if(m&&m.zeit>+n.dataset.bau){an=m.an;zeit=m.uhr||zeit;}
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
    for(let i=0;i<15;i++){
      await new Promise(f=>setTimeout(f,4000));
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
  async function schalte(ziel,uhr){
    if(!schluessel){danach=()=>schalte(ziel,uhr);return frage();}
    n.disabled=$('nz').disabled=true;
    text('Moment …');
    let code=0;
    try{
      code=(await fetch(API+'actions/workflows/ruhe.yml/dispatches',{method:'POST',
        headers:kopf(),body:JSON.stringify({ref:'main',inputs:{stand:ziel?'an':'aus',zeit:uhr.replace('–','-')}})})).status;
    }catch(e){}
    if(code==204||code==200){
      sag('Wird gespeichert, das dauert etwa eine halbe Minute …');
      if(await bestaetigt(ziel,uhr)){
        an=ziel;zeit=uhr;
        leg('ruhe',JSON.stringify({an,uhr,zeit:Math.floor(Date.now()/1000)}));
        sag('');
      }else sag('Noch nicht bestätigt. Bitte die Seite in einer Minute neu laden.');
    }else if(code==401){
      schluessel=null;leg('appkey',null);danach=()=>schalte(ziel,uhr);
      frage('Der Schlüssel stimmt nicht oder ist abgelaufen.');
    }else if(code==403||code==404)
      sag('Das hat GitHub abgelehnt. Beim Schlüssel fehlt das Recht „Actions: Read and write“, oder die Datei ruhe.yml fehlt noch.');
    else sag('Hat nicht geklappt. Bitte gleich nochmal versuchen.'+(code?' ('+code+')':''));
    n.disabled=$('nz').disabled=false;
    zeig();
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
      const x=m.get(k)||{name,an:0,aus:0};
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
  function male(){
    const aktiv=(suchen||[]).filter(x=>x.an);
    $('ps').disabled=arbeitet;
    $('pl').replaceChildren(...(suchen||[]).map(x=>{
      const z=document.createElement('div'), t=document.createElement('div'), s=document.createElement('small');
      const p=document.createElement('button'), w=document.createElement('button');
      z.className='pz'+(x.an?'':' zz');
      s.textContent=x.an?'Sucht':'Pausiert';
      t.append(x.name,s);
      p.textContent=x.an?'Pause':'Weiter';
      w.textContent='Löschen';w.className='rot';
      p.setAttribute('aria-label',x.name+': '+p.textContent);
      w.setAttribute('aria-label',x.name+' löschen');
      const einzig=x.an&&aktiv.length==1;
      p.disabled=w.disabled=arbeitet;
      const zuletzt=()=>meld('Eine Suche muss aktiv bleiben. Füge erst eine neue hinzu.');
      p.onclick=()=>einzig?zuletzt():aendere(x.an?'pause':'weiter',x.name);
      w.onclick=()=>{
        if(einzig) return zuletzt();
        if(w.textContent=='Löschen'){w.textContent='Sicher?';setTimeout(()=>{w.textContent='Löschen';},4000);return;}
        aendere('weg',x.name);
      };
      z.append(t,p,w);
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
  async function aendere(aktion,name){
    if(!schluessel){danach=()=>{oeffne();aendere(aktion,name);};return frage();}
    arbeitet=true;male();
    meld('Wird gespeichert, das dauert etwa eine halbe Minute …');
    let code=0, ok=false;
    try{
      code=(await fetch(API+'actions/workflows/produkt.yml/dispatches',{method:'POST',
        headers:kopf(),body:JSON.stringify({ref:'main',inputs:{aktion,name}})})).status;
    }catch(e){}
    if(code==204||code==200){
      for(let i=0;i<15&&!ok;i++){
        await warte(4000);
        try{
          const l=await hole(), x=l.find(y=>y.name.toLowerCase()==name.toLowerCase());
          ok=aktion=='weg'?!x:!!x&&(aktion=='pause'?!x.an:x.an>0);
          if(ok) suchen=l;
        }catch(e){}
      }
      meld(!ok?'Noch nicht bestätigt. Bitte in einer Minute nochmal nachsehen.'
        :aktion=='neu'||aktion=='weiter'?'Gespeichert! „'+name+'“ wird ab jetzt gesucht. Die Angebote stehen in etwa zwei Minuten auf der Seite.'
        :aktion=='pause'?'Pausiert. Dafür kommen keine Nachrichten mehr.':'Gelöscht.');
      if(ok&&aktion=='neu') $('pn').value='';
      if(ok) neueSeite();
    }else if(code==401){
      schluessel=null;leg('appkey',null);danach=()=>{oeffne();aendere(aktion,name);};
      frage('Der Schlüssel stimmt nicht oder ist abgelaufen.');
    }else if(code==403||code==404)
      meld('Das hat GitHub abgelehnt. Die Datei produkt.yml fehlt noch, oder beim Schlüssel fehlt das Recht „Actions: Read and write“.');
    else meld('Hat nicht geklappt. Bitte gleich nochmal versuchen.'+(code?' ('+code+')':''));
    arbeitet=false;male();
  }
  $('np').onclick=async()=>{
    if(!arbeitet) meld(suchen?'':'Deine Suchen werden geladen …');
    oeffne();
    if(arbeitet) return;
    try{suchen=await hole();if(!arbeitet){male();if($('pm').textContent.includes('geladen')) meld('');}}
    catch(e){meld('Deine Suchen konnten nicht geladen werden. Bitte gleich nochmal öffnen.');}
  };
  $('px').onclick=zu;
  $('pf').onsubmit=e=>{
    e.preventDefault();
    if(arbeitet) return;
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


AUSBLENDEN = lade_wert("AUSBLENDEN", [])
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
    cm_zeile, gespart, cm_preis = cm_vergleich(a, gesamt, auktion, porto)
    weg_damit = any(re.search(m, a["title"], re.IGNORECASE) for m in AUSBLENDEN)
    return "".join([
        f"<div class='k' data-t='{titel.lower()}'",
        f" data-a='{art}' data-p='{gesamt:.2f}' data-s='{sprache(a['title'])}'",
        f" data-l='{zone}' data-u='{int(weg_damit)}' data-d='{datum}'",
        f" data-c='{gespart}' data-cm='{cm_preis}'",
        f" data-id='{html.escape(nummer(a['itemId']))}' data-e='{ende}'>",
        "<button class='hz' aria-label='Merken'>♡</button>",
        "<span class='bl'>" + ("<span class='best'>🏆 Günstigstes</span>"
                               if bestes else "") + "</span>",
        f"<a href='{link}'>",
        f"<img loading='lazy' src='{bild}' alt=''>",
        f"<div><div class='t'>{titel}</div>",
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
REITER = [("./", "eBay", None), ("amazon.html", "Amazon", "amazon.html"),
          ("paypal.html", "PayPal", "paypal.html"),
          ("sammlung.html", "Sammlung", "sammlung.html")]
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


def reiter(aktiv):
    if len(REITER) < 2:
        return ""
    links = "".join(
        f"<a href='{ziel}?v={BAU}'" + (" style='font-size:14px'" if len(REITER) > 3 else "") + (" class='an' aria-current='page'" if ziel == aktiv
                               else "") + f">{text}</a>"
        for ziel, text, _ in REITER
    )
    return (f"<div class='tabs' style='grid-template-columns:repeat({len(REITER)},"
            f"1fr)'>{links}</div>")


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
                or land not in EU or not a.get("price")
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
    f"<title>{NAME}</title>{KOPFZEILEN}<style>{CSS}</style>",
    reiter("./"),
    ("<div class='marke'><img src='symbol.png' alt=''><div>" if SYMBOL else "<div><div>")
    + f"<h1>{NAME}</h1>",
    f"<div class='stand'>Stand: {jetzt}</div></div></div><div class='stand kn2'>",
    ruhe_knopf(),
    "<button id='np'>＋ Produkt</button></div>",
    "<div id='nm' role='status' hidden></div>",
    push_status(),
    "<div id='eb' hidden></div>",
    "<input id='q' placeholder='Suchen…'>",
    "<select id='s'>",
    "<option value='neu'>Neueste zuerst</option>",
    "<option value='bald'>Endet bald (Auktionen)</option>",
    "<option value='billig'>Günstigste zuerst</option>",
    "<option value='teuer'>Teuerste zuerst</option>",
    "<option value='cm'>Günstig gegenüber Cardmarket</option>",
    "</select>",
    "<div class='reihe'>",
    "<button class='an' data-g='alle'>Alle Produkte</button>",
]
for i, name in enumerate(gruppen):
    seite.append(f"<button data-g='{i}'>{html.escape(name)}</button>")
seite += [
    "</div><div class='reihe'>",
    "<button class='an' data-a='alle'>Alles</button>",
    "<button data-a='sofort'>Sofort-Kauf</button>",
    "<button data-a='auktion'>Auktion</button>",
    "<button data-a='herz'>❤️ Gemerkt</button>",
    "<button data-a='aus'>Ausgeblendet</button></div>",
    "<div class='zwei'><select id='sp' aria-label='Sprache'>",
    "<option value=''>Alle Sprachen</option><option value='de'>Deutsch</option>",
    "<option value='en'>Englisch</option>",
    "<option value='x'>Nicht erkennbar</option></select>",
    "<select id='la' aria-label='Standort'><option value=''>Alle Länder</option>",
    "<option value='de'>Deutschland</option>",
    "<option value='de eu'>EU mit Deutschland</option>",
    "<option value='welt'>Außerhalb der EU</option></select>",
    "<input id='pv' inputmode='decimal' placeholder='Preis von €'>",
    "<input id='pb' inputmode='decimal' placeholder='Preis bis €'></div>",
    "<button id='zr' hidden>✕ Filter zurücksetzen</button>",
]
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
for i, (name, angebote) in enumerate(gruppen.items()):
    seite.append(f"<section data-g='{i}'>")
    seite.append(f"<h2>{html.escape(name)} · <b>{len(angebote)}</b></h2>")
    seite.append(cardmarket_knoepfe(name))
    seite.append("<div class='gitter'>")
    bestes = guenstigstes(angebote)
    seite += [karte(a, a["itemId"] == bestes) for a in angebote.values()]
    seite.append("</div></section>")
ZEITEN = [
    (5, "5 Minuten"), (10, "10 Minuten"), (15, "15 Minuten"),
    (30, "30 Minuten"), (45, "45 Minuten"), (60, "60 Minuten"),
    (90, "1,5 Stunden"), (120, "2 Stunden"), (180, "3 Stunden"),
    (360, "6 Stunden"), (720, "12 Stunden"), (1440, "1 Tag"),
    (2880, "2 Tage"),
]
SCHNELL = (10, 30, 60)
seite.append("<p id='leer' hidden>Keine passenden Angebote.</p>")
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
    "<h4>Meine Suchen</h4><div id='pl'></div><button id='px'>Schließen</button></div>"
    "<div id='b4' hidden><h3>🌙 Ruhe von wann bis wann?</h3>"
    "<p>In dieser Zeit kommen keine einzelnen Nachrichten, danach eine "
    "Zusammenfassung.</p><div class='uz'><label>Von<select id='zv'></select>"
    "</label><label>Bis<select id='zb'></select></label></div><p id='zm'></p>"
    "<button id='zs'>Speichern und einschalten</button>"
    "<button id='zx'>Abbrechen</button></div></div>"
)
seite.append(f"<script>{JS}</script>")

os.makedirs("_site", exist_ok=True)
if SYMBOL:
    shutil.copy("symbol.png", "_site/symbol.png")
for ziel, _, datei in REITER:
    if datei:
        with open(datei, encoding="utf-8") as f:
            inhalt = f.read()
        inhalt = re.sub(r'<div class="tabs">.*?</div>', lambda _: reiter(ziel),
                        inhalt, count=1, flags=re.DOTALL)
        inhalt = inhalt.replace("</head>", KOPFZEILEN + "</head>", 1)
        with open("_site/" + datei, "w", encoding="utf-8") as f:
            f.write(inhalt)
with open("_site/index.html", "w", encoding="utf-8") as f:
    f.write("\n".join(seite))
with open("_site/version.json", "w", encoding="utf-8") as f:
    json.dump({"v": BAU}, f)
with open("_site/stand.json", "w", encoding="utf-8") as f:
    json.dump(stand, f)

if preise:
    with open("_site/preise.json", "w", encoding="utf-8") as f:
        json.dump(preise, f, ensure_ascii=False, separators=(",", ":"))
    print("Cardmarket-Preise:", len(preise["p"]), "Produkte, Stand", preise["stand"])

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
