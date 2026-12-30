"""Gemeinsames für melder.py (Push) und uebersicht.py (Webseite)"""
import re

DEAL = 0.20  # ab 20 % unter Cardmarket gibt es ein Feuer (nur Sofort-Kauf)


def push_modi():
    """Liest aus produkte.txt, wofür das Handy klingelt: alle, deals oder aus"""
    modi = {}
    try:
        with open("produkte.txt", encoding="utf-8-sig") as f:
            zeilen = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return modi
    for zeile in zeilen:
        teile = [t.strip() for t in zeile.split("|")]
        for t in teile[1:]:
            if t.startswith("push=") and not zeile.startswith("#"):
                modi[teile[0]] = t[5:]
    return modi


def wunschpreise():
    """Liest aus produkte.txt, bis zu welchem Preis das Handy klingelt: {Name: Euro}"""
    grenzen = {}
    try:
        with open("produkte.txt", encoding="utf-8-sig") as f:
            zeilen = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return grenzen
    for zeile in zeilen:
        teile = [t.strip() for t in zeile.split("|")]
        for t in teile[1:]:
            if re.fullmatch(r"bis=\d+(\.\d+)?", t) and not zeile.startswith("#"):
                grenzen[teile[0]] = float(t[4:])
    return grenzen


def wortform(text):
    text = re.sub(r"[^a-z0-9äöüß]+", " ", text.lower().replace("é", "e"))
    return f" {text.strip()} "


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
    "delta herrschaft": "delta reign", "dunkelnacht": "pitch black",
    "wachsendes chaos": "chaos rising", "optimale ordnung": "perfect order",
    "erhabene helden": "ascended heroes",
    "flinke fäuste": "flowing fists", "weg des champs": "champion s path",
    "verborgenes schicksal": "hidden fates", "glänzendes schicksal": "shining fates",
    "zenit der könige": "crown zenith",
    "karmesin purpur": "scarlet violet", "schwert schild": "sword shield",
    "sonne mond": "sun moon",
}


def neue_sets(pruefen=False, datei="sets.txt"):
    """Neue Sets aus sets.txt: [{en, de, tag, wort}]. Mit pruefen=True: Liste der Fehler"""
    liste, fehler = [], []
    try:
        with open(datei, encoding="utf-8-sig") as f:
            zeilen = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return ["sets.txt fehlt"] if pruefen else []
    for nr, zeile in enumerate(zeilen, 1):
        if not zeile.strip() or zeile.startswith("#"):
            continue
        teile = [t.strip() for t in zeile.split("|")]
        # Namen müssen eindeutig sein: Ein einzelnes Allerweltswort würde fremde Titel treffen
        gut = (len(teile) == 4 and all(re.fullmatch(r"[\w’'&\- ]{4,40}", t) for t in teile[:2])
               and len(wortform(teile[0]).strip()) >= 6 and len(wortform(teile[1]).strip()) >= 6
               and re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?", teile[2])
               and re.fullmatch(r"[A-Za-zÄÖÜäöüß0-9]{3,20}", teile[3])
               and wortform(teile[3]) in wortform(teile[1]))
        if not gut:
            fehler.append(f"sets.txt Zeile {nr} stimmt nicht")
            continue
        liste.append({"en": teile[0], "de": teile[1], "tag": teile[2], "wort": teile[3]})
    return fehler if pruefen else liste


for _s in neue_sets():  # bekannte Sets behalten ihren Eintrag
    SETS.setdefault(wortform(_s["de"]).strip(), wortform(_s["en"]).strip())
REIHEN = ("scarlet violet", "sword shield", "sun moon")
FIGUREN = {"simsala": "alakazam", "baojian": "chien pao", "eisenhals": "iron jugulis",
           "despotar": "tyranitar", "liberlo": "cinderace", "gortrom": "rillaboom",
           "intelleon": "inteleon"}
FUELL = set("""pokemon tcg karten sammelkarten sammelkartenspiel kartenspiel booster boosters
boosterpacks packs pack display box boosterbox er 18 18er 18x 36 36er 36x 1 1x sv sv01 sv1 kp01 kp1 de deu deutsch
deutsche deutsches german ger englisch english en eng neu new ovp sealed versiegelt original
originalverpackt und and mit in the x top scarlet violet sword shield sun moon trainer elite etb ttb
versand kostenlos blitzversand sofort lieferbar ungeöffnet inkl set serie series""".split())
UNSICHER = re.compile(
    r"\b([2-9]|[1-9]\d)\s?(x|×|stück|stk)\b|\bx\s?([2-9]|1\d)\b|\b(lot|konvolut|case|sammlung|"
    r"auswahl|wählen|choose|leer\w*|empty|japan\w*|jp|korean\w*|korea|chines\w*|china|thai\w*|"
    r"indones\w*|coin|münze|promo only|einzel\w*|beschädigt\w*|damaged|geöffnet\w*|opened|proxy|"
    r"acryl\w*|schutz\w*|hülle\w*|halb\w*|half)\b", re.IGNORECASE)


def namen_liste(preise):
    """preise.json als Nachschlagewerk: Name -> [Nummer, Name, Trend, Günstigstes]"""
    return {wortform(p[1]).strip(): p for p in (preise or {"p": []})["p"]}


def cm_produkt(titel, CM_NAMEN):
    # "2x Booster" beschreibt den Inhalt, "2x Booster Box" sind mehrere Stück
    ohne_inhalt = re.sub(r"\b\d{1,2}\s?x?\s?(booster|boosterpacks?|packs?|karten)\b"
                         r"(?![\s-]*(box|display|bundle))", " ", titel, flags=re.IGNORECASE)
    if UNSICHER.search(ohne_inhalt):
        return None
    t = wortform(titel)
    for deutsch, englisch in {**SETS, **FIGUREN}.items():
        t = t.replace(f" {deutsch} ", f" {englisch} ")
    t = t.replace(" karmesin und purpur ", " scarlet violet ").replace(" schwert und schild ", " sword shield ")
    t = t.replace(" kollektion ", " collection ").replace(" knockout ", " knock out ").replace(" tinbox ", " tin box ")
    if " knock out " in t and " collection " in t:
        if " display " in t or " karton " in t:
            return None  # ganzer Karton mit mehreren Stück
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
    klein = re.search(r" (18|18er|18x) ", t)
    gross = re.search(r" (36|36er|36x) ", t)
    if bool(klein) == bool(gross):  # Größe steht nicht (eindeutig) im Titel
        return None
    return CM_NAMEN.get(name + ende + (" 18 boosters" if klein else ""))


def mit_auswahl(a):
    """Angebot mit Varianten: der Preis gilt nur für die billigste Auswahl"""
    return bool(a.get("itemGroupType") or a.get("itemGroupHref") or a.get("priceDisplayCondition"))


def ist_neu(a):
    """eBay-Zustand 1000 bis 1999 ist neu. Ohne Angabe gilt das Angebot als neu."""
    return str(a.get("conditionId") or "1000").startswith("1")


def ist_deal(gesamt, wert):
    """Mindestens 20 % günstiger, aber nicht unglaubwürdig billig"""
    return 0.4 <= gesamt / wert <= 1 - DEAL


# --- Tippfehler-Suche: findet Angebote, die andere übersehen ---
NORMALE = set("""pokemon pokémon display tin box kollektion collection booster bundle deutsch
trainer elite top premium""".split())
TIPP_NAME = "Tippfehler-Funde"
TIPP_ALLGEMEIN = ("(Pokemn,Pokmon,Pokeman,Pockemon,Pokomon,Pokemo) "
                  "(Display,Tin,Kollektion,Collection,Trainer)")
TIPP_WORTE = {w: "Pokemon" for w in "Pokemn Pokmon Pokeman Pockemon Pokomon Pokemo".split()}


def varianten(wort):
    """Häufige Vertipper: ein Buchstabe fehlt oder zwei sind vertauscht"""
    n = len(wort)
    mitte = sorted(range(1, n), key=lambda i: abs(i - n / 2))
    fehlt = [wort[:i] + wort[i + 1:] for i in mitte]
    dreher = [wort[:i] + wort[i + 1] + wort[i] + wort[i + 2:] for i in mitte if i < n - 1]
    paare = [v for paar in zip(fehlt, dreher + [""] * n) for v in paar]
    return [v for v in dict.fromkeys(paare) if v and v.lower() != wort.lower()]


def tippfehler(begriff):
    """Aus 'Karmesin Purpur Display' wird '(Karmsin,Karemsin,...) Purpur Display'"""
    teile = re.findall(r"\([^)]*\)|\S+", begriff)
    worte = [t.strip("()").split(",") for t in teile]
    ziel = next((i for i, w in enumerate(worte)
                 if all(len(x) >= 5 and x.lower() not in NORMALE for x in w)), None)
    if ziel is None:
        return "", {}
    rest = " ".join(t for i, t in enumerate(teile)
                    if i != ziel and not all("mon" in x and x.lower() in NORMALE for x in worte[i]))
    if not rest:
        return "", {}
    richtig = {x.lower() for w in worte for x in w}
    listen = [[(v, w) for v in varianten(w)] for w in worte[ziel]]
    gewaehlt, platz = {}, 100 - len(rest) - 3
    for runde in zip(*listen):
        for variante, wort in runde:
            if len(variante) + 1 <= platz and variante.lower() not in richtig:
                gewaehlt[variante] = wort
                platz -= len(variante) + 1
    return f"({','.join(gewaehlt)}) {rest}", gewaehlt


def berichtigt(titel, worte):
    """Titel mit richtigem Wort, oder None, wenn gar kein Tippfehler drinsteht"""
    for falsch, wort in worte.items():
        neu, zahl = re.subn(rf"(?<!\w){re.escape(falsch)}(?!\w)", wort, titel, flags=re.IGNORECASE)
        if zahl:
            return neu
    return None


# --- Amazon-Artikel und ihre Produktnummer bei Cardmarket ---
AMAZON = {
    "B0H8SVZJ12": 895577, "B0H8SVVJNX": 895578, "B0F3JMMCBN": 813966, "B0HGFPYPBV": 903944,
    "B0GZLF7S4B": 885544, "B0GGJBGWD1": 865407, "B0DGY2S5N1": 784951, "B0FNRMCVVS": 834800,
    "B0H8SX6F9J": 922971, "B0H8T2DHNX": 922972, "B0H8T3F66P": 895551, "B0HGFN92L4": 903955,
    "B0GSWW3VTB": 877294, "B0CYNYTXS7": 761229, "B0H8SZ918N": 895574, "B0GVK9M5WB": 873312,
    "B0H29VV2HJ": 884751, "B0H8SSWNHB": 895560, "B0H8T3M9KW": 895576, "B0H8T5LMYY": 895575,
    "B0H8SWP7XM": 895561, "B0HGF9K6J2": 903945, "B0GZL4H3Q2": 885539, "B0GSWLRPTH": 877284,
    "B0GGJ6D8RQ": 865404, "B0DTQ5XQ62": 798924, "B0DJH7DL1K": 784953, "B0H8SXWDNC": 895745,
    "B0H8T2Z3VM": 895746, "B0H8T3KD5W": 895558, "B0H8SV4JX6": 895557, "B0H8SXT69F": 895563,
    "B0H8SV6X9S": 895562, "B0G7HBD1R2": 864108, "B0GGHSKQ48": 862173, "B0GGJ7KCW6": 862174,
    "B0GVN137WD": 878504, "B0GVN4RCJY": 878505, "B0H9SFPVTD": 894474, "B0H9S7R8N3": 894475,
    "B0H8SY4X2C": 895553, "B0H8T5DX4B": 895555, "B0H8SSKYLT": 895554, "B0H5CCX3CM": 888922,
    "B0HGFBWVW9": 903948, "B0GZL4RVJ9": 885533, "B0GSWW4NWN": 877290, "B0GGJ7QDMJ": 865398,
    "B0FTG6B335": 846739, "B0FP2Z6LFM": 834820, "B0H8SW6YZ8": 895567, "B0DX2CRGM6": 798940,
    "B0H8SWNTZ8": 895564, "B0H8SY7RKC": 895568, "B0H8T5D462": 895571, "B0H8T69GVL": 895570,
    "B0H8T2VBFV": 895566, "B0GY14Q8NT": 878507, "B0GY11NPL4": 878508, "B0GY11CT5S": 878510,
    "B0DX2D5D82": 798939, "B0DX2G6CT6": 798935, "B0H8T22TCG": 895556, "B0GY17G1F6": 878509,
    "B0FPMWPD3Y": 833712,
}
