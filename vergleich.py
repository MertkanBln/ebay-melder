"""Günstigster deutscher Sofort-Kauf bei eBay für jeden Amazon-Artikel.

Regel: lieber kein Preis als ein falscher. Ein Angebot zählt nur, wenn Set, Produkt,
Figur, Sprache, Zustand und Versand eindeutig sind.
"""
import re

from gemeinsam import wortform

SPRACHE = "(deutsch,german,DE)"
EU = set("DE AT BE BG HR CY CZ DK EE FI FR GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split())

# Set-Kürzel wie in amazon.html
SETS = {
    "D": "delta herrschaft|delta reign", "N": "dunkelnacht|pitch black",
    "W": "wachsendes chaos|chaos rising", "O": "optimale ordnung|perfect order",
    "E": "erhabene helden|ascended heroes", "F": "fatale flammen|phantasmal flames",
    "P": "prismatische entwicklung(en)?|prismatic evolutions?",
    "T": "stürmische funken|stuermische funken|surging sparks",
    "Z": "maskerade im zwielicht|twilight masquerade",
    "J": "30 jahre|30 jahr|30 jähriges|30th|30 jubiläum|30 geburtstag|30 celebration",
}
MEGA = "mega entwicklung(en)?|mega evolutions?"  # steht auch bei anderen neuen Sets im Titel

FIGUREN = {
    "psiana": "espeon", "nachtara": "umbreon", "quajutsu": "greninja", "feelinara": "sylveon",
    "mew": "mew", "mewtu": "mewtwo", "ditto": "ditto", "zygarde": "zygarde",
    "relaxo": "snorlax", "heiteira": "blissey", "flambirex": "emboar", "glurak": "charizard",
    "gengar": "gengar", "pixi": "clefable", "darkrai": "darkrai", "zeraora": "zeraora",
    "lucario": "lucario", "kokowei": "exeggutor", "jurob": "seel", "bithora": "binacle",
    "glutexo": "charmeleon", "endivie": "chikorita", "sniebel": "sneasel",
    "entoron": "golduck", "lapras": "lapras", "driftlon": "drifloon",
    "zurrokex": "scraggy", "mauzi": "meowth", "pikachu": "pikachu", "riffex": "toxtricity",
    "volbeat": "volbeat", "meganie": "meganium", "galagladi": "gallade",
    "aquana": "vaporeon", "evoli": "eevee", "impergator": "feraligatr",
}

ARTEN = {
    "upc": r"ultra premium\w*|ultrapremium\w*|upc", "super": r"super premium|spc",
    "display": r"displays?|booster box|boosterbox|18er box",
    "mini": r"mini tins?|minitins?|mini tin box(en)?", "tin": r"tins?|tinbox|tin box",
    "trainer": r"top trainer|toptrainer|elite trainer|trainer box|trainerbox|etb|ttb",
    "bundle": r"bundles?|boosterbundles?", "ordner": r"ordner|binder|sammelalbum|album",
    "figur": r"figuren?|figure|figurenkollektion", "deck": r"kampfdecks?|battle decks?|decks?",
    "blister": r"blisters?|\w+blister", "poster": r"poster\w*", "sticker": r"(tech ?)?sticker\w*",
    "partner": r"(erste[rn]? )?partner|first partner",
}
PREMIUM = r"\w*premium\w*|upc"
KOLLEKTION = r"\w*kollektion|collection|box|spezialkollektion"

RAUS = [
    r"leere?[rsnm]?|empty|ohne|without|nur|only|no",
    r"\w*hüllen?|acryl\w*|acrylic|protector|\w*schutz\w*|sleeves?|case|cases|karton|vitrine|halter\w*",
    r"codes?|codekarten?|codecards?|online code|digital\w*|proxy|fake|replika|replica|custom|repack|mystery",
    r"geöffnete?[srn]?|geoeffnet|opened|angebrochen\w*|beschädigt\w*|defekt\w*|damaged|dellen?|"
    r"eingedellt\w*|risse?|gerissen|mängel|b ware|gebraucht",
    r"einzelkarten?|einzelne[rsn]?|einzelbooster|single|loose|lose|psa|cgc|bgs|holo|reverse|promokarte",
    r"vorbestell\w*|preorder|pre order|vorverkauf|vvk|presale|pre sale|anzahlung|reserviert",
    r"auswahl|auswählen|wähle\w*|wählbar|wahl|verschiedene|diverse|oder|or|konvolut|lot|sammlung|"
    r"beide|both|alle|all|komplett set|je|jeweils|stückzahl",
    r"aus (?!deutschland|nichtraucher\w*|de )\w+|inhalt|zubehör|\w*trenner|marker|münzen?|coins?|"
    r"\w*anleitung|regelheft|energiekarten|energie karten|promo (karte|karten|card|cards)",
    r"japanische?[rsn]?|japan|jp|jpn|koreanische?[rsn]?|korean?|chinesische?[rsn]?|chinese|china",
    r"französische?[rsn]?|french|francais|français|italienische?[rsn]?|italian\w*|"
    r"spanische?[rsn]?|spanish|español|polnische?[rsn]?|polish|holländisch|dutch",
    r"englische?[rsn]?|english|eng",
    r"pokemon center|pokemoncenter|pc etb|pkc",
]
RAUS = re.compile(r" (" + "|".join(RAUS) + r") ")
FREMD_KURZ = re.compile(r"\b(EN|FR|IT|ES|JP|KR|CN|PL|NL|UK|US)\b")
FAHNEN = re.compile("🇬🇧|🇺🇸|🇯🇵|🇫🇷|🇮🇹|🇪🇸|🇰🇷|🇨🇳")
DEUTSCH = re.compile(r"\bdeutsche?[rsn]?\b|\bgerman\b|\bger\b|\bdeu\b|🇩🇪", re.IGNORECASE)
DE_KURZ = re.compile(r"(?<!aus )(?<!Aus )(?<!from )(?<!Versand )(?<!in )\bDE\b")
MEHRERE = re.compile(r" ([2-9]|1[0-9]|[2-9][0-9]) ?x (?!(booster|boosterpacks?|packs?|karten) )"
                     r"| x ?([2-9]|1[0-9]) | \d+ (stück|stk|pieces|pcs|displays|tins|boxen|bundles) "
                     r"| (2er|4er|5er|6er|8er|10er|12er) ")


def hat(muster, t):
    return re.search(f" ({muster}) ", t) is not None


def namen_in(t):
    return {d for d, e in FIGUREN.items() if hat(f"{d}s?|{e}", t)}


def arten_in(t):
    da = {a for a, m in ARTEN.items() if hat(m, t)}
    if "mini" in da:  # "Mini Tin" ist kein großes Tin
        da.discard("tin")
    return da


def lies_artikel(zeile):
    """'209.99|B0H8SVZJ12|J|Ultra-Premium-Kollektion Psiana ex' -> alles, was stimmen muss"""
    preis, asin, kuerzel, name = [x.strip() for x in zeile.split("|")]
    t = wortform(name)
    arten = arten_in(t)
    if "tin-box" in name.lower():
        arten = {"tin"}
    figuren = [d for d in t.split() if d in FIGUREN]
    return {
        "asin": asin, "preis": float(preis), "set": kuerzel, "name": name, "arten": arten,
        "figuren": figuren, "premium": hat(PREMIUM, t),
        "blister": 3 if " 3er " in t else 2 if " 2er " in t else 0,
        "tagnacht": "tag" if " tag " in t else "nacht" if " nacht " in t else "",
        "xy": t.split()[-1] if "glurak" in t else "", "illumina": " illumina " in t,
        "serie": 3 if " serie 3 " in t else 0,
    }


def ist_deutsch(titel):
    if FREMD_KURZ.search(titel) or FAHNEN.search(titel):
        return False
    return bool(DEUTSCH.search(titel) or DE_KURZ.search(titel))


def einwand(artikel, titel):
    """Warum ist das nicht genau dieser Amazon-Artikel? Leer, wenn alles passt."""
    t = wortform(titel)
    if not ist_deutsch(titel):
        return "Sprache"
    if RAUS.search(t):
        return "Wort " + RAUS.search(t)[1]
    # Set
    sets = {k for k, m in SETS.items() if hat(m, t)}
    if artikel["set"] == "M":
        if sets or not hat(MEGA, t):
            return "Set"
    elif artikel["set"] == "X" or artikel["name"].startswith("Mega-Flambirex"):
        if sets - {artikel["set"]}:
            return "Set"
    elif sets != {artikel["set"]}:
        return "Set"
    # Stückzahl
    if not artikel["serie"] and hat("set (von )?[2-9]|[2-9] set", t):
        return "Menge"
    if MEHRERE.search(t.replace(" 2er ", " ") if artikel["blister"] == 2 else t):
        if not artikel["tagnacht"] or re.search(r" [2-9] ?x | x ?[2-9] ", t):
            return "Menge"
    # Art
    arten, soll = arten_in(t), artikel["arten"]
    if artikel["tagnacht"]:
        anders = "nacht|night" if artikel["tagnacht"] == "tag" else "tag|day"
        selbst = "tag|day" if artikel["tagnacht"] == "tag" else "nacht|night"
        if "mini" not in arten or arten - {"mini", "bundle", "display"}:
            return "Art"
        if not hat(selbst, t) or hat(anders, t) or not arten & {"bundle", "display"}:
            return "Art"
    elif arten != soll:
        return "Art"
    if "display" in soll and (not hat("18|18er|18x", t) or hat("36|36er|36x", t)):
        return "Art"
    if not soll and not hat(KOLLEKTION, t):
        return "Art"
    if artikel["premium"] and not hat(PREMIUM, t):
        return "Art"
    if not artikel["premium"] and not soll and hat(PREMIUM, t):
        return "Art"
    if artikel["blister"]:
        drei = hat("3er|3 pack|3pack|3 booster|3x|3 x|3 boosterpacks|dreier|3erblister", t)
        zwei = hat("2er|2 pack|2pack|2 booster|2x|2 x|2 boosterpacks|zweier|2erblister", t)
        if (drei, zwei) != (artikel["blister"] == 3, artikel["blister"] == 2):
            return "Art"
    if artikel["serie"] and (not hat("(serie|series|set|vol|teil) 3", t)
                             or hat("(serie|series|set|vol|teil) [124-9]", t)):
        return "Art"
    if artikel["illumina"] and not hat("illumina|illumina city|lumiose", t):
        return "Art"
    if not artikel["illumina"] and hat("illumina|lumiose", t):
        return "Art"
    # Figur: die richtige muss drinstehen, keine fremde dazu
    figuren = artikel["figuren"]
    if figuren:
        da = namen_in(t)
        if figuren[0] not in da or da - set(figuren):
            return "Figur"
        if artikel["name"].startswith("Relaxo") and da != set(figuren):
            return "Figur"
    if artikel["xy"]:
        form = re.findall(r" (?:glurak|charizard) (?:ex )?([xy]) ", t)
        if form != [artikel["xy"]] or " x " in t and " y " in t:
            return "Figur"
    return ""


def passt(artikel, titel):
    return not einwand(artikel, titel)


# Wenige breite Suchen statt 65 einzelner, das schont das Tageslimit von eBay.
# (Suchwörter, Mindestpreis)
SUCHEN = [
    ("(30,30th) (Ultra,UPC,Ultrapremium)", 105),
    ("(30,30th) (Jahre,Celebration) (Premium,Ordner,Binder,Ditto)", 20),
    ("(30,30th) (Mew,Mewtu,Mewtwo) (Figuren,Figur,Figure,Figurenkollektion)", 18),
    ("(30,30th) (Jahre,Celebration) (Trainer,ETB,TTB)", 27),
    ("(30,30th) (Jahre,Celebration) (Bundle,Boosterbundle)", 15),
    ("(30,30th) (Jahre,Celebration) (Tin,Tins,Minitin,Tinbox)", 7),
    ("(30,30th) (Quajutsu,Feelinara,Greninja,Sylveon,Kampfdeck,Deck)", 12),
    ("(30,30th) (Jahre,Celebration) (Poster,Posterkollektion,Sticker)", 9),
    ("(30,30th) (Evoli,Eevee) (Blister,Doppelblister)", 6),
    ("(Prismatische,Prismatic) (Super,Premium,Figuren,Figur)", 40),
    ("(Herrschaft,Dunkelnacht,Ordnung,Funken,Reign,Pitch,Perfect,Surging) Display", 45),
    ("(Herrschaft,Reign,Chaos,Rising) (Trainer,ETB,TTB)", 27),
    ("Delta (Herrschaft,Reign) (Bundle,Boosterbundle,Blister)", 8),
    ("(Dunkelnacht,Pitch) (Bundle,Boosterbundle,Blister)", 8),
    ("Chaos (Wachsendes,Rising) (Bundle,Boosterbundle,Blister)", 8),
    ("(Optimale,Perfect) (Bundle,Boosterbundle,Blister)", 8),
    ("(Funken,Surging) (Bundle,Boosterbundle)", 15),
    ("(Prismatische,Prismatic) (Bundle,Boosterbundle,Tin,Tins,Minitin)", 7),
    ("(Zwielicht,Twilight) (Trainer,ETB,TTB)", 30),
    ("(Sniebel,Sneasel,Entoron,Golduck) Blister", 8),
    ("Mega (Glurak,Charizard,Gengar,Pixi,Clefable,Darkrai,Zeraora) (Tin,Tins)", 12),
    ("(Illumina,Lumiose) (Tin,Tins,Minitin)", 6),
    ("Mega (Zygarde,Quajutsu,Greninja) Premium", 22),
    ("(Relaxo,Snorlax) (Heiteira,Blissey)", 22),
    ("(Flambirex,Emboar) (Kollektion,Collection,Box)", 12),
    ("(Partner,Partners) (Serie,Series)", 9),
]
HOECHSTENS = 5000
SEITEN = 3  # höchstens 3 x 200 Angebote je Suche


def gesamt(a):
    """(Gesamtpreis, Versand) oder None, wenn etwas nicht eindeutig ist"""
    preis = a.get("price") or {}
    if preis.get("currency") != "EUR" or a.get("priceDisplayCondition"):
        return None
    versand = [float(o["shippingCost"]["value"]) for o in a.get("shippingOptions") or []
               if (o.get("shippingCost") or {}).get("value") is not None
               and o["shippingCost"].get("currency") == "EUR"]
    if not versand:
        return None
    return round(float(preis["value"]) + min(versand), 2), min(versand)


def brauchbar(a):
    """Neu, nur Sofort-Kauf, ohne Varianten, aus der EU"""
    kauf = a.get("buyingOptions") or []
    return ("FIXED_PRICE" in kauf and "AUCTION" not in kauf
            and not a.get("itemGroupType") and not a.get("itemGroupHref")
            and str(a.get("conditionId", "1000")) == "1000"
            and (a.get("itemLocation") or {}).get("country") in EU)


def vergleiche(zeilen, suche, trends):
    """zeilen: Artikel aus amazon.html, suche(begriff, ab, start) -> Antwort von eBay,
    trends: {Amazon-Nummer: Cardmarket-Trend in Euro} nur zur Plausibilität.
    Ergebnis: {Amazon-Nummer: Angebot, None = nichts Sicheres gefunden}"""
    artikel = [lies_artikel(z) for z in zeilen]
    angebote, luecken = {}, []
    for begriff, ab in SUCHEN:
        try:
            for seite in range(SEITEN):
                antwort = suche(f"{begriff} {SPRACHE}", ab, seite * 200)
                for a in antwort.get("itemSummaries") or []:
                    angebote[a["itemId"]] = a
                if (seite + 1) * 200 >= antwort.get("total", 0):
                    break
            else:
                print("Vergleich, zu viele Treffer:", begriff, antwort.get("total"))
        except OSError as fehler:
            print("Vergleich, Suche übersprungen:", begriff, fehler)
            luecken.append(begriff)
    if len(luecken) == len(SUCHEN):
        return {}
    beste = {x["asin"]: None for x in artikel}
    for a in angebote.values():
        summe = gesamt(a) if brauchbar(a) else None
        if not summe:
            continue
        treffer = [x for x in artikel if passt(x, a["title"])]
        if len(treffer) != 1:  # nicht eindeutig
            continue
        x = treffer[0]
        richt = trends.get(x["asin"]) or x["preis"]
        if not 0.5 <= summe[0] / richt <= 3:  # vermutlich etwas anderes
            continue
        alt = beste[x["asin"]]
        if alt is None or summe[0] < alt["g"]:
            beste[x["asin"]] = {
                "g": summe[0], "v": summe[1], "t": a["title"], "u": a["itemWebUrl"],
                "b": (a.get("image") or {}).get("imageUrl", ""),
                "l": a["itemLocation"]["country"], "w": int(summe[0] / richt < 0.7),
            }
    for x in artikel:  # nur Zahlen ins Protokoll, keine Angebote
        if not beste[x["asin"]]:
            gruende = {}
            for a in angebote.values():
                t = wortform(a["title"])
                if arten_in(t) == x["arten"] and (not x["figuren"] or x["figuren"][0] in namen_in(t)):
                    summe = gesamt(a)
                    g = einwand(x, a["title"]) or ("Zustand" if not brauchbar(a) else
                                                   "Versand" if not summe else "Preis")
                    gruende[g] = gruende.get(g, 0) + 1
            print("Vergleich, nichts für", x["set"], x["name"], gruende)
    if luecken:  # bei Aussetzern nicht "kein Angebot" behaupten
        beste = {k: v for k, v in beste.items() if v}
    return beste
