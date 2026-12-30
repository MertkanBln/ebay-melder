"""Was genau hat der Verkäufer falsch geschrieben, und wie schlimm ist es?

Kleiner Fehler: nur ein Wort wie Pokemon ist vertippt.
Großer Fehler:  Set, Produkt oder Pokémon ist falsch geschrieben, oder es sind mehrere Fehler.
"""
import json
import re

from gemeinsam import SETS, neue_sets, varianten

PRODUKT = """Kollektion Collection Display Trainer Booster Boosterbundle Premium Deutsch Sammelkarten
Karmesin Purpur Schwert Schild Celebration Violet Scarlet Sword Shield Originalverpackt Versiegelt
Entwicklung Entwicklungen Evolution Evolutions Prismatische Prismatic Herrschaft Obsidianflammen
Reisegefährten Stellarkrone Paradoxrift Sammelkartenspiel Boosterpack Knock""".split()
KURZ = {"mon", "pokemon"}
# echte Wörter, die einem gesuchten Wort nur ähnlich sehen
ECHT = set("""flamme flames fates fähig sagen sterne stern krone kronen reisen reise ordner ordnung
helden held chaos rising display displays trainers boosters kollektionen collections sealed
karten karte power tower figur figuren neues neuer unlimited limited edition original englisch
english german france japan italian spanish versand schnell kostenlos händler shield shields
deutsche deutscher deutsches evolving evolved purple violett violette funkeln funke sword swords
paket pakete packung packungen partner partners champion champions battle battles promo promos
serie series sleeved blister bundles special spezial master masters pokeball pokebälle pokemons
pokémons pocket monster monsters clash clashed white black reign reigns dunkel nacht""".split())


def _grund(text):
    return text.lower().replace("é", "e")


def _wortliste():
    worte = {}
    for satz in [*SETS, *SETS.values()]:
        for w in satz.split():
            if len(w) >= 5:
                worte[w] = w[0].upper() + w[1:]
    for w in PRODUKT:
        worte[_grund(w)] = w
    try:
        with open("pokemon_namen.json", encoding="utf-8") as f:
            for en, de in json.load(f).items():
                for w in (en, de):
                    if len(w) >= 6 and w.isalpha():
                        worte.setdefault(_grund(w), w)
    except (OSError, ValueError):
        pass
    worte["pokemon"] = "Pokemon"
    return worte


WORTE = _wortliste()


def abstand(a, b, hoechstens):
    """Wie viele Buchstaben sind falsch? Ein Dreher zählt als ein Fehler."""
    if abs(len(a) - len(b)) > hoechstens:
        return hoechstens + 1
    vor, zeile = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        neu = [i]
        for j, y in enumerate(b, 1):
            k = min(zeile[j] + 1, neu[-1] + 1, zeile[j - 1] + (x != y))
            if vor and j > 1 and x == b[j - 2] and a[i - 2] == y:
                k = min(k, vor[j - 2] + 1)
            neu.append(k)
        vor, zeile = zeile, neu
    return zeile[-1]


def _beugung(wort):
    """Displays, Kollektionen, deutsches: richtige Formen bekannter Wörter"""
    return any(wort.endswith(e) and wort[:-len(e)] in WORTE for e in ("s", "n", "e", "en", "er", "es")) \
        or any(wort + e in WORTE for e in ("s", "n", "e", "en", "er", "es"))


PAARE = {(a, b) for satz in [*SETS, *SETS.values()] for a, b in zip(satz.split(), satz.split()[1:])}


def richtig(wort, davor="", danach=""):
    """Das gemeinte Wort oder None, wenn nichts eindeutig ist"""
    w = _grund(wort)
    if len(w) < 5 or w in WORTE or w in ECHT or not w.isalpha() or _beugung(w):
        return None
    grenze = 2 if len(w) >= 9 else 1
    funde = {}
    for ziel in WORTE:
        if ziel[0] != w[0] or abs(len(ziel) - len(w)) > grenze:
            continue
        n = abstand(w, ziel, grenze)
        if n <= grenze:
            funde.setdefault(n, []).append(ziel)
    if not funde:
        return None
    beste = funde[min(funde)]
    if len(beste) > 1:  # 'Fatale Flamen': das Nachbarwort entscheidet zwischen Flammen und Flames
        beste = [z for z in beste if (_grund(davor), z) in PAARE or (z, _grund(danach)) in PAARE]
    return WORTE[beste[0]] if len(beste) == 1 else None


def fehler(titel, bekannt):
    """[(falsch, richtig), ...] in der Reihenfolge des Titels.
    bekannt: die Vertipper, nach denen gesucht wurde, z. B. {'Pokemn': 'Pokemon'}"""
    klein = {k.lower(): v for k, v in bekannt.items()}
    liste, schon = [], set()
    alle = re.findall(r"[^\W\d_]+", titel)
    for i, wort in enumerate(alle):
        k = wort.lower()
        if k in schon:
            continue
        ziel = klein.get(k) or richtig(
            wort, alle[i - 1] if i else "", alle[i + 1] if i + 1 < len(alle) else "")
        if ziel and _grund(ziel) != _grund(wort):
            schon.add(k)
            liste.append((wort, ziel))
    return liste


def gross(liste):
    return len(liste) > 1 or any(_grund(r) not in KURZ for _, r in liste)


def verbessert(titel, liste):
    """Titel mit allen Wörtern richtig geschrieben, für den Cardmarket-Vergleich"""
    for falsch, ziel in liste:
        titel = re.sub(rf"(?<!\w){re.escape(falsch)}(?!\w)", ziel, titel)
    return titel


# --- Allgemeine Suche nach Vertippern, auch bei Set- und Produktnamen ---
# Richtig: so schreiben es Verkäufer oft falsch. Formen ohne Umlaut fehlen, die findet eBay selbst.
VERTIPPER = {
    "Display": "Dispaly Displya Dsiplay Disply Diplay Displey",
    "Kollektion": "Kolektion Kollektoin Kollketion Kollekion Kolletion Kollektin",
    "Collection": "Colection Collecton Collektion Collcetion",
    "Booster": "Boster Bosster Boosster Boostr",
    "Trainer": "Tranier Trianer Trainr Triner",
    "Flammen": "Flamen Flammn", "Fatale": "Fatle Fattale",
    "Stürmische": "Stürmsche Stürmiche Strümische", "Funken": "Funkn",
    "Prismatische": "Prismatsche Prismatiche Prismatishe", "Entwicklung": "Entwiklung Entwicklug Entwickung",
    "Entwicklungen": "Entwiklungen Entwickungen Entwicklugen",
    "Karmesin": "Karmesien Karmsin Kamesin Karmisin", "Purpur": "Pupur Purpru",
    "Reisegefährten": "Reisegefärten Reisgefährten Reisegefährtn", "Rivalen": "Rivallen Rivaln Riwalen",
    "Herrschaft": "Herschaft Herrschaf Herrschft", "Dunkelnacht": "Dunkelnach Dunklenacht",
    "Obsidianflammen": "Obsidianflamen Obsidanflammen", "Stellarkrone": "Stelarkrone Stellerkrone",
    "Paradoxrift": "Paradoxriff Paradoxrif", "Maskerade": "Maskarade Maskerad",
    "Zwielicht": "Zwilicht Zwielich", "Schicksale": "Schiksale Schicksaale",
    "Gewalten": "Gewallten", "Erhabene": "Erhabne Erhabende", 
    "Optimale": "Optmale Optimle", "Wachsendes": "Waschendes Wachsends",
    "Glurak": "Glurack Gluark Glurk", "Pikachu": "Pickachu Pikatchu Pikachuu",
    "Charizard": "Charizad Charizrad Charzard", "Rayquaza": "Raquaza Rayquasa",
}
for _s in neue_sets():  # neue Sets bekommen automatisch ein paar typische Vertipper
    for _w in re.findall(r"[^\W\d_]{6,}", _s["de"]):
        if _w not in VERTIPPER:
            _v = [v for v in varianten(_w)[:4] if _grund(v) not in WORTE and _grund(v) not in ECHT and not _beugung(_grund(v))]
            if _v:
                VERTIPPER[_w] = " ".join(_v)
MEHR_POKEMON = "Pokmeon Pokemom Pokemonn Pokenon Poekmon Pokimon Pokeom".split()
WARE = "(Display,Booster,Box,Tin)"
VERSIEGELT = re.compile(r"display|boost|bost|box|\btins?\b|bundle|blister|[ck]ol+[a-z]*[kc][a-z]*n\b|premium|ttb|etb", re.I)


def pakete():
    """[(Suchbegriff, {falsch: richtig})], jeder höchstens 100 Zeichen lang, immer gleich eingeteilt"""
    fertig = []

    def packe(paare, vorn, hinten):
        platz, jetzt = 100 - len(vorn) - len(hinten) - 4, {}
        for falsch, wort in paare:
            if jetzt and len(",".join([*jetzt, falsch])) > platz:
                fertig.append((f"{vorn} ({','.join(jetzt)}) {hinten}".strip(), jetzt))
                jetzt = {}
            jetzt[falsch] = wort
        fertig.append((f"{vorn} ({','.join(jetzt)}) {hinten}".strip(), jetzt))

    ware = ("Display", "Kollektion", "Collection", "Booster", "Trainer")
    alle = [(f, w, i) for w, fs in VERTIPPER.items() for i, f in enumerate(fs.split())]
    packe([(f, "Pokemon") for f in MEHR_POKEMON], "", "(Display,Tin,Kollektion,Booster,Box)")
    packe([(f, w) for f, w, _ in alle if w in ware], "Pokemon", "")
    packe([(f, w) for f, w, _ in alle if w not in ware], "Pokemon", WARE)
    return fertig
