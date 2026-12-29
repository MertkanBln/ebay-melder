"""Produkt-Katalog im Reiter Markt: Kategorien, deutsche Namen, Preise und Verlauf"""
import bisect
import json
import os
import re

import produktinfo
from bilder import kennung
from gemeinsam import SETS, wortform

# Schlüssel: (Mehrzahl, Einzahl)
KATEGORIEN = {
    "ttb": ("Top-Trainer-Boxen", "Top-Trainer-Box"), "bundle": ("Boosterbundles", "Boosterbundle"),
    "d36": ("36er Displays", "36er Display"), "d18": ("18er Displays", "18er Display"),
    "center": ("Pokémon-Center-Boxen", "Pokémon-Center-Box"),
    "upc": ("Ultra-Premium", "Ultra-Premium-Kollektion"), "koll": ("Kollektionen", "Kollektion"),
    "tin": ("Tin-Boxen", "Tin-Box"), "mini": ("Mini-Tins", "Mini-Tin"),
    "blister": ("Blister", "Blister"), "booster": ("Einzelne Booster", "Booster"),
}
MIT_SET = ("ttb", "bundle", "d36", "d18", "center", "booster")
WEG = re.compile(r"\bEmpty\b|\bCoins?\b|\bCases?\b|Promos\b|\bCase$|\bCards?\)|Code Card|Prerelease|"
                 r"Build & Battle|Costco|Sheet|Playmat|Sampling|Trainer Kit|Battle Deck")
FERN = re.compile(r"Japan|\bJP\b|Chinese|Korean|^CS|Indonesian|Thai|Taiwan|Special Set|Gym Promo|"
                  r"Starter Set|Terastal|Pokémon Card\b|Gift Box|Special Box|\bDX\b|Tokyo|Osaka|Fukuoka|Kanazawa")
WESTLICH = re.compile(r"Elite Trainer Box|3-Pack Blister|Booster Bundle|Mini Tins?: | Theme Deck|"
                      r"Build & Battle|Checklane|Neo Revelation Booster|Legendary Treasures Booster")
SONSTIGES = {5798, 6231}  # Sammelboxen ohne festes Set (Schwert & Schild, Mega-Entwicklung)
with open("pokemon_namen.json", encoding="utf-8") as datei:
    POKEMON = json.load(datei)
FORMEN = {"Galarian": "Galar-", "Alolan": "Alola-", "Paldean": "Paldea-", "Hisuian": "Hisui-",
          "Mega": "Mega-"}
WOERTER = [
    (r"Ultra-Premium Collection", "Ultra-Premium-Kollektion"),
    (r"Super-Premium Collection", "Super-Premium-Kollektion"),
    (r"Premium Tournament Collection( Box)?", "Premium-Turnierkollektion"),
    (r"Premium Figure Collection", "Premium-Figuren-Kollektion"),
    (r"Premium Collection( Box)?", "Premium-Kollektion"), (r"Special Collection", "Spezial-Kollektion"),
    (r"Figure Collection", "Figuren-Kollektion"), (r"Binder Collection", "Ordner-Kollektion"),
    (r"Poster Collection", "Poster-Kollektion"), (r"Pin Collection", "Pin-Kollektion"),
    (r"Tech Sticker Collection", "Tech-Sticker-Kollektion"), (r"\bCollection\b", "Kollektion"),
    (r"(\d)-Pack Blister", r"\1er-Blister"), (r"Premium Checklane Blister", "Premium-Blister"),
    (r"Checklane Blister", "Blister"), (r"\((\w\w) Version\)", r"(\1-Version)"),
    (r"Mini Tin\b", "Mini-Tin"), (r"(?<!Mini-)\bTin(?=$| \()", "Tin-Box"), (r"(?<=\w)['’]s\b", "s"),
]
PAAR = re.compile(r"\b(?:(" + "|".join(FORMEN) + r") )?("
                  + "|".join(sorted(map(re.escape, POKEMON), key=len, reverse=True)) + r")\b(?!-)")
MIT_FORM = re.compile(r"\b(" + "|".join(FORMEN) + r") (?=[A-ZÄÖÜ][a-zäöü]+ (?:ex|EX|GX|V)\b)")


# englische Set-Namen, für die es einen deutschen gibt
UEBERSETZT = re.compile("(" + "|".join(
    re.escape(n.title()).replace("30Th", "30th").replace("Champion\\ S", "Champion[’']s").replace("\\ ", "(?: | & )")
    for n in {*SETS.values(), *produktinfo.NAMEN} if n != "151") + ") (?!Mini|Tins)")


def einteilen(liste):
    """{Produktnummer: Kategorie} für alles, was es bei uns zu kaufen gibt"""
    westen = {p[5] for p in liste if WESTLICH.search(p[1]) and not FERN.search(p[1])}
    westen |= SONSTIGES
    ergebnis = {}
    for p in liste:
        name, art = p[1], p[4]
        if WEG.search(name) or FERN.search(name) or p[5] not in westen:
            continue
        k = None
        if "Elite Trainer Box" in name:
            k = "center" if "Pokémon Center" in name else "ttb"
        elif name.endswith(" Booster Bundle"):
            k = "bundle"
        elif name.endswith("(18 Boosters)"):
            k = "d18"
        elif name.endswith(" Booster Box"):
            k = "d36"
        elif re.search(r"(Ultra|Super)-Premium Collection", name):
            k = "upc"
        elif art == 1014 and "Display" not in name and "Bundle" not in name:
            k = "mini" if "Mini Tin" in name else "tin"
        elif art == 1083 and "Blister" in name:
            k = "blister"
        elif art == 52 and name.endswith(" Booster"):
            k = "booster"
        elif art == 1015 and re.search(r"Collection|\bBox\b|Chest|Calendar|Toolkit", name):
            k = "koll"
        if k:
            ergebnis[p[0]] = k
    return ergebnis


def pokemon_deutsch(text):
    text = PAAR.sub(lambda m: FORMEN.get(m[1], "") + POKEMON[m[2]], text)
    return MIT_FORM.sub(lambda m: FORMEN[m[1]], text)


def set_teil(name, kat):
    """'Obsidian Flames Elite Trainer Box' -> 'Obsidian Flames'"""
    ende = {"bundle": r" Booster Bundle$", "d36": r" (Enhanced )?Booster Box$",
            "d18": r" Booster Box \(18 Boosters\)$", "booster": r" (Sleeved )?Booster$",
            "ttb": r" Elite Trainer Box( Plus)?", "center": r":? Pokémon Center|:? Elite Trainer Box( Plus)?"}
    return re.sub(ende[kat], "", name).strip()


def beschreibe(name, kat):
    """Deutscher Name, Erscheinen als JJJJ-MM und Infos für die Produktansicht"""
    if kat in MIT_SET:
        rest = re.sub(r"[()\[\]:]", " ", set_teil(name, kat))
        satz, variante = produktinfo.zerlege(rest)
        zusatz = " Enhanced" if "Enhanced" in name else " Sleeved" if "Sleeved" in name else ""
        if " Plus" in name and kat == "ttb":
            zusatz = " Plus"
        deutsch = pokemon_deutsch(produktinfo.deutsch(rest)) + zusatz
        return re.sub(r"\s+", " ", deutsch), produktinfo.ERSCHIENEN.get(satz, ""), produktinfo.info(
            rest, KATEGORIEN[kat][1], plus=" Plus" in name, bonus="Enhanced" in name)
    if kat == "mini":  # 'Kanto Friends Mini Tins: Bulbasaur Tin' -> 'Kanto Friends: Bulbasaur Mini Tin'
        name = re.sub(r"(?<!Mini) Tin(?=$| \()", " Mini Tin", name.replace(" Mini Tins:", ":"))
    if kat == "upc":  # Set steht hier ohne Doppelpunkt vorn
        teil = re.match(r"(.+?) (?=(Ultra|Super)-Premium Collection)", name)
        if teil and wortform(teil[1]).strip() in produktinfo.ERSCHIENEN:
            name = name.replace(" ", ": ", 1) if " " not in teil[1] else (
                teil[1] + ": " + name[len(teil[0]):])
    vorn, doppelpunkt, hinten = name.partition(": ")
    satz = wortform(vorn).strip()
    wann = produktinfo.ERSCHIENEN.get(satz, "") if doppelpunkt else ""
    if wann:
        vorn = produktinfo.deutsch(vorn)
    elif not doppelpunkt:  # '30th Celebration Sylveon ex Tin': Set steht ohne Doppelpunkt vorn
        teil = UEBERSETZT.match(name)
        if teil:
            vorn = produktinfo.deutsch(teil[1]) + ": " + name[teil.end():]
            wann = produktinfo.ERSCHIENEN.get(wortform(teil[1]).strip(), "")
    elif vorn == "Black Bolt & White Flare":
        vorn, wann = "Schwarze Blitze & Weiße Flammen", "2025-07"
    deutsch = pokemon_deutsch(vorn + doppelpunkt + hinten)
    for muster, neu in WOERTER:
        deutsch = re.sub(muster, neu, deutsch)
    info = {"e": "", "i": []}
    anzahl = re.search(r"\b([1-3])-Pack Blister", name)
    if anzahl:
        info["b"] = int(anzahl[1])
        info["i"] = [f"{anzahl[1]} Boosterpack{'s' if anzahl[1] != '1' else ''}", "Extra-Karte oder Beigabe"]
        if anzahl[1] == "3" and wann >= "2025-09":
            info["u"] = 1599
    return deutsch, wann, info


def baue(preise, tage, bilder, ordner="_site/"):
    """Schreibt katalog.json (Liste) und kurven/0-19.json (Verlauf, Infos und Bild)"""
    arten = einteilen(preise["p"])
    schluessel = list(KATEGORIEN)
    liste, teile = [], [{} for _ in range(20)]
    # Produkte ohne bekanntes Datum werden nach ihrer Cardmarket-Nummer einsortiert,
    # die steigt mit der Zeit (ältere Nummern sagen nichts aus)
    anker = sorted((n, produktinfo.ERSCHIENEN.get(produktinfo.zerlege(set_teil(p[1], "ttb"))[0], ""))
                   for p in preise["p"] for n in [p[0]] if arten.get(n) == "ttb" and n > 300000)
    nummern = [n for n, _ in anker]
    for p in preise["p"]:
        kat = arten.get(p[0])
        if not kat:
            continue
        name, wann, info = beschreibe(p[1], kat)
        liste.append([p[0], name, schluessel.index(kat), p[2], wann, info.get("b", 0), p[1],
                      wann or (anker[bisect.bisect(nummern, p[0]) - 1][1]
                               if nummern and p[0] >= nummern[0] else ""),
                      kennung(bilder.get(p[0]))])
        teile[p[0] % 20][p[0]] = {"n": name, "a": KATEGORIEN[kat][1], "c": p[2],
                                  "k": [w.get(str(p[0])) for w in tage.values()],
                                  **({"f": bilder[p[0]]} if p[0] in bilder else {}), **info}
    with open(ordner + "katalog.json", "w", encoding="utf-8") as f:
        json.dump({"k": [KATEGORIEN[k][0] for k in schluessel], "s": schluessel,
                   "a": [KATEGORIEN[k][1] for k in schluessel], "p": liste},
                  f, ensure_ascii=False, separators=(",", ":"))
    os.makedirs(ordner + "kurven", exist_ok=True)
    for i, teil in enumerate(teile):
        with open(f"{ordner}kurven/{i}.json", "w", encoding="utf-8") as f:
            json.dump(teil, f, ensure_ascii=False, separators=(",", ":"))
    print("Katalog:", len(liste), "Produkte")
