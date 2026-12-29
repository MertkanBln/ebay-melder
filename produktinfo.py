"""Infos zu den Produkten im Reiter Markt: Erscheinen, UVP und Inhalt.

Quellen: Bulbapedia, pokecompare.com, samuraiswordtokyo.com, techtrotree.co.uk (Inhalt),
tcgcheck.de (deutsche UVP). Was nicht sicher ist, bleibt leer.
"""
from gemeinsam import SETS, wortform

NAMEN = {"delta reign": "Delta-Herrschaft", "mega evolution": "Mega-Entwicklung",
         "30th celebration": "30 Jahre", "obsidian flames": "Obsidianflammen",
         "scarlet violet": "Karmesin & Purpur", "sword shield": "Schwert & Schild"}
VARIANTEN = {"ice rider calyrex": "Schimmelreiter-Coronospa",
             "shadow rider calyrex": "Rappenreiter-Coronospa", "roaring moon": "Donnersichel",
             "iron valiant": "Eisenkrieger", "iron leaves": "Eisenblatt",
             "walking wake": "Windewoge", "mega lucario": "Mega-Lucario",
             "mega gardevoir": "Mega-Guardevoir", "koraidon": "Koraidon", "miraidon": "Miraidon"}
ERSCHIENEN = {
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
UVP = {"Top-Trainer-Box": 5499, "Boosterbundle": 2999, "18er Display": 8982, "Display": 17964}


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


def info(name, art):
    """Alles für die Produktansicht: erschienen, Booster, UVP, Inhalt"""
    satz, variante = zerlege(name)
    wann = ERSCHIENEN.get(satz, "")
    ergebnis = {"e": f"{MONATE[int(wann[5:]) - 1]} {wann[:4]}" if wann else "", "i": []}
    if wann >= "2023-03":  # ab Karmesin & Purpur gilt die heutige Preisliste
        ergebnis["u"] = UVP[art]
    if art != "Top-Trainer-Box":
        ergebnis["b"] = {"Boosterbundle": 6, "18er Display": 18, "Display": 36}[art]
        ergebnis["i"] = [f"{ergebnis['b']} Boosterpacks", "Kein Zubehör, nur Booster"]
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
