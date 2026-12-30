"""Infos zu den Produkten im Reiter Markt: Erscheinen, UVP und Inhalt.

Quellen: Bulbapedia, pokecompare.com, samuraiswordtokyo.com, techtrotree.co.uk (Inhalt),
tcgcheck.de (deutsche UVP). Was nicht sicher ist, bleibt leer.
"""
from gemeinsam import SETS, neue_sets, wortform

NAMEN = {"delta reign": "Delta-Herrschaft", "mega evolution": "Mega-Entwicklung",
         "30th celebration": "30 Jahre", "obsidian flames": "Obsidianflammen",
         "scarlet violet": "Karmesin & Purpur", "sword shield": "Schwert & Schild", "sun moon": "Sonne & Mond"}
VARIANTEN = {"ice rider calyrex": "Schimmelreiter-Coronospa",
             "shadow rider calyrex": "Rappenreiter-Coronospa", "roaring moon": "Donnersichel",
             "iron valiant": "Eisenkrieger", "iron leaves": "Eisenblatt",
             "walking wake": "Windewoge", "mega lucario": "Mega-Lucario",
             "mega gardevoir": "Mega-Guardevoir", "fjul": "mit Nachtara", "gvse": "mit Psiana", "koraidon": "Koraidon", "miraidon": "Miraidon"}
ERSCHIENEN = {
    "base set": "1999-01", "jungle": "1999-06", "fossil": "1999-10", "base set 2": "2000-02",
    "team rocket": "2000-04", "gym heroes": "2000-08", "gym challenge": "2000-10",
    "neo genesis": "2000-12", "neo discovery": "2001-06", "neo revelation": "2001-09",
    "neo destiny": "2002-02", "legendary collection": "2002-05", "expedition base set": "2002-09",
    "aquapolis": "2003-01", "skyridge": "2003-05", "ex ruby sapphire": "2003-07",
    "ex sandstorm": "2003-09", "ex dragon": "2003-11", "ex team magma vs team aqua": "2004-03",
    "ex hidden legends": "2004-06", "ex firered leafgreen": "2004-09",
    "ex team rocket returns": "2004-11", "ex deoxys": "2005-02", "ex emerald": "2005-05",
    "ex unseen forces": "2005-08", "ex delta species": "2005-10", "ex legend maker": "2006-02",
    "ex holon phantoms": "2006-05", "ex crystal guardians": "2006-08",
    "ex dragon frontiers": "2006-11", "ex power keepers": "2007-02", "diamond pearl": "2007-05",
    "mysterious treasures": "2007-08", "secret wonders": "2007-11", "great encounters": "2008-02",
    "majestic dawn": "2008-05", "legends awakened": "2008-08", "stormfront": "2008-11",
    "platinum": "2009-02", "rising rivals": "2009-05", "supreme victors": "2009-08",
    "arceus": "2009-11", "heartgold soulsilver": "2010-02", "unleashed": "2010-05",
    "undaunted": "2010-08", "triumphant": "2010-11", "call of legends": "2011-02",
    "black white": "2011-04", "emerging powers": "2011-08", "noble victories": "2011-11",
    "next destinies": "2012-02", "dark explorers": "2012-05", "dragons exalted": "2012-08",
    "boundaries crossed": "2012-11", "plasma freeze": "2013-05", "legendary treasures": "2013-11",
    "xy": "2014-02", "flashfire": "2014-05", "primal clash": "2015-02", "double crisis": "2015-03",
    "breakthrough": "2015-11", "evolutions": "2016-11", "sun moon": "2017-02",
    "ultra prism": "2018-02", "sword shield": "2020-02", "battle styles": "2021-03",
    "evolving skies": "2021-08",
    "plasma storm": "2013-02", "plasma blast": "2013-08", "furious fists": "2014-08",
    "phantom forces": "2014-11", "roaring skies": "2015-05", "ancient origins": "2015-08",
    "breakpoint": "2016-02", "generations": "2016-02", "fates collide": "2016-05",
    "steam siege": "2016-08", "guardians rising": "2017-05", "burning shadows": "2017-08",
    "shining legends": "2017-10", "crimson invasion": "2017-11", "forbidden light": "2018-05",
    "celestial storm": "2018-08", "dragon majesty": "2018-09", "lost thunder": "2018-11",
    "team up": "2019-02", "unbroken bonds": "2019-05", "unified minds": "2019-08",
    "hidden fates": "2019-08", "cosmic eclipse": "2019-11", "rebel clash": "2020-05",
    "darkness ablaze": "2020-08", "champion s path": "2020-09", "vivid voltage": "2020-11",
    "shining fates": "2021-02", "chilling reign": "2021-06", "celebrations": "2021-10",
    "fusion strike": "2021-11", "brilliant stars": "2022-02", "astral radiance": "2022-05",
    "pokemon go": "2022-07", "lost origin": "2022-09", "silver tempest": "2022-11",
    "crown zenith": "2023-01", "scarlet violet": "2023-03", "paldea evolved": "2023-06",
    "obsidian flames": "2023-08", "151": "2023-09", "paradox rift": "2023-11",
    "paldean fates": "2024-01", "temporal forces": "2024-03", "twilight masquerade": "2024-05",
    "shrouded fable": "2024-08", "stellar crown": "2024-09", "surging sparks": "2024-11",
    "prismatic evolutions": "2025-01", "journey together": "2025-03",
    "destined rivals": "2025-05", "black bolt": "2025-07", "white flare": "2025-07",
    "mega evolution": "2025-09", "phantasmal flames": "2025-11", "ascended heroes": "2026-01",
    "perfect order": "2026-03", "chaos rising": "2026-05", "pitch black": "2026-07",
    "30th celebration": "2026-09", "delta reign": "2026-11", "flowing fists": "2027-02",
}
for _s in neue_sets():  # aus sets.txt, von Hand Eingetragenes geht vor
    _en = wortform(_s["en"]).strip()
    ERSCHIENEN.setdefault(_en, _s["tag"][:7])
    if _en not in NAMEN:
        NAMEN[_en] = _s["de"]
MONATE = ("Januar Februar März April Mai Juni Juli August September Oktober November "
          "Dezember").split()
ZEHN = {"generations", "shining legends", "dragon majesty", "hidden fates", "champion s path",
        "shining fates", "pokemon go", "crown zenith"}  # Spezial-Sets mit 10 Boostern
PROMO = {
    "generations": "Shaymin-EX", "shining legends": "Ho-Oh", "dragon majesty": "Agoyon-GX",
    "hidden fates": "Lavados & Zapdos & Arktos-GX", "champion s path": "Glurak-V",
    "shining fates": "Evoli-VMAX", "celebrations": "Quajutsu ☆", "pokemon go": "Mewtu-V",
    "crown zenith": "Lucario-VSTAR", "scarlet violet koraidon": "Koraidon",
    "scarlet violet miraidon": "Miraidon", "paldea evolved": "Pikachu",
    "obsidian flames": "Glumanda", "151": "Relaxo", "paradox rift roaring moon": "Brüllschweif",
    "paradox rift iron valiant": "Eisenbündel", "paldean fates": "Mimigma",
    "temporal forces walking wake": "Flatterhaar", "temporal forces iron leaves": "Eisendorn",
    "twilight masquerade": "Ogerpon", "shrouded fable": "Infamomo", "stellar crown": "Noctuh",
    "surging sparks": "Magneton", "prismatic evolutions": "Evoli",
    "journey together": "Ns Zorua", "destined rivals": "Team Rockets Woingenau",
    "black bolt": "Voltolos", "white flare": "Boreos",
    "mega evolution mega gardevoir": "Simsala", "mega evolution mega lucario": "Riolu",
    "phantasmal flames": "Knarbon", "ascended heroes": "Ns Zekrom",
    "perfect order": "Balgoras", "chaos rising": "Fynx", "pitch black": "Zarude",
    "30th celebration": "Nidorina", "delta reign": "Kyogre", "flowing fists": "Riolu",
}
UVP = {"Top-Trainer-Box": 5499, "Boosterbundle": 2999, "18er Display": 8982, "36er Display": 17999,
       "Booster": 499, "Pokémon-Center-Box": 6199}


def zerlege(name):
    """'Paradox Rift Roaring Moon' -> ('paradox rift', 'roaring moon')"""
    n = wortform(name).strip()
    for s in sorted(ERSCHIENEN, key=len, reverse=True):
        if f"{n} ".startswith(s + " "):
            return s, n[len(s):].strip()
    return n, ""


def deutsch(name):
    """Deutscher Set-Name, sonst bleibt der englische"""
    satz, variante = zerlege(name)
    d = NAMEN.get(satz) or next(
        (" ".join(w if w in ("im", "in", "der", "des", "und") else w.capitalize()
                  for w in de.split()) for de, en in SETS.items() if en == satz), None)
    if not d:
        return name
    return d + (" " + VARIANTEN.get(variante, variante.title()) if variante else "")


def info(name, art, plus=False, bonus=False):
    """Alles für die Produktansicht: erschienen, Booster, UVP, Inhalt"""
    satz, variante = zerlege(name)
    wann = ERSCHIENEN.get(satz, "")
    ergebnis = {"e": f"{MONATE[int(wann[5:]) - 1]} {wann[:4]}" if wann else "", "i": []}
    if wann >= ("2025-09" if art == "Pokémon-Center-Box" else "2023-03"):  # ab Karmesin & Purpur gilt die heutige Preisliste
        ergebnis["u"] = UVP[art]
    if art == "Booster":
        return ergebnis
    if art == "Pokémon-Center-Box":
        if wann >= "2023-03" or satz in ("pokemon go", "crown zenith"):
            ergebnis["b"] = 11 if wann >= "2023-03" else 12
            ergebnis["i"] = [f"{ergebnis['b']} Boosterpacks", "2 Promokarten, eine mit Center-Stempel",
                             "Kartenhüllen, Zubehör und Sammelbox"]
        return ergebnis
    if art != "Top-Trainer-Box":
        ergebnis["b"] = {"Boosterbundle": 6, "18er Display": 18, "36er Display": 36}[art]
        ergebnis["i"] = [f"{ergebnis['b']} Boosterpacks",
                         "1 Bonus-Karte" if bonus else "Kein Zubehör, nur Booster"]
        return ergebnis
    if plus:  # Schwert & Schild Top-Trainer-Box Plus
        ergebnis["b"] = 12
        ergebnis["i"] = ["12 Boosterpacks aus 4 Sets", "1 Promokarte " + variante.split()[-1].title() + "-V",
                         "Kartenhüllen, Energiekarten und Zubehör"]
        return ergebnis
    if not wann:
        return ergebnis
    if satz == "celebrations":
        ergebnis["i"] = ["10 Boosterpacks Celebrations mit je 4 Karten",
                         "5 weitere Boosterpacks aus Schwert & Schild"]
    else:
        ergebnis["b"] = (7 if satz == "plasma storm" else 10 if satz in ZEHN
                         else 9 if wann >= "2023-03" else 8)
        ergebnis["i"] = [f"{ergebnis['b']} Boosterpacks"]
    promo = PROMO.get(f"{satz} {variante}".strip()) or PROMO.get(satz)
    if promo:
        ergebnis["i"].append(f"1 Promokarte {promo}")
    if satz == "30th celebration":
        ergebnis["i"].append("65 Kartenhüllen und 16 Glanz-Energiekarten")
    elif satz == "champion s path":
        ergebnis["i"].append("65 Kartenhüllen und 45 Energiekarten")
    elif wann >= "2025-09":
        ergebnis["i"].append("65 Kartenhüllen und 40 Energiekarten")
    else:
        ergebnis["i"].append("Kartenhüllen und Energiekarten")
    ergebnis["i"].append("Würfel, Zubehör und Sammelbox")
    return ergebnis
