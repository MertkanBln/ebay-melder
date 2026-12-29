import ast, base64, html, json, os, time
import urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def abruf(url, daten=None, kopf=None):
    anfrage = urllib.request.Request(url, data=daten, headers=kopf or {})
    with urllib.request.urlopen(anfrage, timeout=30) as antwort:
        return json.load(antwort)


def lade_suchen():
    with open("melder.py", encoding="utf-8") as f:
        for k in ast.parse(f.read()).body:
            if isinstance(k, ast.Assign):
                if getattr(k.targets[0], "id", "") == "SUCHEN":
                    return ast.literal_eval(k.value)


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
}
BASIS = "https://api.ebay.com/buy/browse/v1/item_summary/search?"

gruppen = {}
for name, begriff in lade_suchen().items():
    gruppe = gruppen.setdefault(name.replace("Knockout", "Knock Out"), {})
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

# --- Nicht mehr online: gespeichert werden nur Artikelnummer, Produkt, Datum ---
SEITE = "https://mertkanbln.github.io/ebay-melder/"
ARTIKEL = "https://api.ebay.com/buy/browse/v1/item/"
MAX_PRUEFEN = 60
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
fehlend = [(n, w) for n, w in stand["online"].items() if n not in aktuell]
spaeter = fehlend[MAX_PRUEFEN:]
noch_da = []
for n, (artikel_id, name) in fehlend[:MAX_PRUEFEN]:
    if ist_weg(artikel_id):
        weg[n] = [name, heute.isoformat()]
    else:
        noch_da.append((n, [artikel_id, name]))

grenze = (heute - timedelta(days=TAGE)).isoformat()
weg = {n: w for n, w in weg.items() if w[1] >= grenze}
stand = {"online": {**dict(spaeter), **dict(noch_da), **aktuell}, "weg": weg}

CSS = """
:root{color-scheme:dark}
body{margin:0;padding:16px;background:#0e1117;color:#eef;
font-family:-apple-system,sans-serif}
h1{margin:0;font-size:28px}
.stand{color:#8b93a7;margin:4px 0 14px}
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
.w button{width:100%;min-height:44px;margin-top:8px;border-radius:10px;
white-space:normal;padding:6px}
.w .er{border-color:#ffcb05;background:none;color:#ffcb05;font-weight:700}
.w .er.an{background:#ffcb05;color:#111}
.w .er:disabled{border-color:#2a3040;color:#8b93a7;font-weight:400}
.w .zeit{display:flex;align-items:center;justify-content:center;
min-height:44px;margin-top:8px;border:1px solid #2a3040;border-radius:10px;font-size:14px}
.w p{font-size:12px;line-height:1.4;color:#8b93a7;margin:8px 0 0}
.k img{width:100%;aspect-ratio:1;object-fit:contain;background:#fff}
.k div{padding:10px}
.k div div{padding:0}
.t{font-size:13px;line-height:1.35;height:4em;overflow:hidden}
.p{font-size:18px;font-weight:700;margin:6px 0}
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
[hidden]{display:none!important}
"""

JS = """
const q=document.getElementById('q');
const s=document.getElementById('s');
let g='alle', art='alle';
function zeigen(){
  document.querySelectorAll('section').forEach(sec=>{
    let n=0;
    sec.querySelectorAll('.k').forEach(k=>{
      const ok=k.dataset.t.includes(q.value.toLowerCase())
        && (art=='alle' || k.dataset.a==art);
      k.hidden=!ok;
      if(ok) n++;
    });
    sec.querySelector('h2 b').textContent=n;
    sec.hidden = g!='alle' && sec.dataset.g!=g;
  });
}
function sortieren(){
  document.querySelectorAll('.gitter').forEach(box=>{
    [...box.children].sort((x,y)=>{
      if(s.value=='neu') return y.dataset.d.localeCompare(x.dataset.d);
      if(s.value=='billig') return x.dataset.p-y.dataset.p;
      return y.dataset.p-x.dataset.p;
    }).forEach(k=>box.appendChild(k));
  });
}
document.querySelectorAll('.reihe button').forEach(b=>b.onclick=()=>{
  b.parentNode.querySelectorAll('button')
    .forEach(x=>x.classList.remove('an'));
  b.classList.add('an');
  if(b.dataset.g) g=b.dataset.g;
  else art=b.dataset.a;
  zeigen();
});
q.oninput=zeigen;
s.onchange=sortieren;
sortieren();

// Auktions-Erinnerung über den Kalender des Handys
let gewaehlt={};
try{gewaehlt=JSON.parse(localStorage.getItem('kalender')||'{}')}catch(e){}
function neu(typ,text,klasse){
  const x=document.createElement(typ);
  x.textContent=text;
  if(klasse) x.className=klasse;
  return x;
}
function knopf(w){
  const k=w.closest('.k'), ende=Date.parse(k.dataset.e);
  const da=gewaehlt[k.dataset.id];
  const b=neu('button','⏰ Erinnern','er');
  if(da){b.textContent='✓ '+da+' Min gewählt';b.classList.add('an');}
  if(ende<Date.now()+60000){b.textContent='Beendet';b.disabled=true;}
  b.onclick=()=>{ if(w.children.length>1) knopf(w); else menue(w,k,ende); };
  w.replaceChildren(b);
}
function menue(w,k,ende){
  [10,30,60].filter(m=>ende-m*60000>Date.now()+30000).forEach(m=>{
    const l=neu('a',m+' Min vorher','zeit');
    l.href='kalender/'+k.dataset.id+'-'+m+'.ics';
    l.onclick=()=>{
      gewaehlt[k.dataset.id]=m;
      try{localStorage.setItem('kalender',JSON.stringify(gewaehlt))}catch(e){}
      setTimeout(()=>knopf(w),500);
    };
    w.append(l);
  });
  w.append(neu('p',w.children.length>1?'Öffnet deinen Kalender. Dort auf Hinzufügen tippen.':'Endet in wenigen Minuten.'));
}
document.querySelectorAll('.w').forEach(knopf);
"""


def zeitpunkt(wort, datum, klasse):
    if not datum:
        return ""
    zeit = datetime.fromisoformat(datum.replace("Z", "+00:00"))
    zeit = zeit.astimezone(ZoneInfo("Europe/Berlin"))
    text = zeit.strftime("%d.%m.%Y, %H:%M")
    return f"<div class='{klasse}'>{wort}:<br>{text} Uhr</div>"


def karte(a):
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
    return "".join([
        f"<div class='k' data-t='{titel.lower()}'",
        f" data-a='{art}' data-p='{wert}' data-d='{datum}'",
        f" data-id='{html.escape(nummer(a['itemId']))}' data-e='{ende}'>",
        f"<a href='{link}'>",
        f"<img loading='lazy' src='{bild}' alt=''>",
        f"<div><div class='t'>{titel}</div>",
        f"<div class='p'>{euro} {waehrung}</div>",
        f"<span class='a {art}'>{text}</span>",
        zeitpunkt("Eingestellt", datum, "d"),
        zeitpunkt("Endet", ende, "d e"),
        "</div></a>",
        "<div class='w'></div>" if ende else "",
        "</div>",
    ])


jetzt = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M")
seite = [
    "<!doctype html><html lang='de'><meta charset='utf-8'>",
    "<meta name='robots' content='noindex'>",
    "<meta name='viewport' content='width=device-width, initial-scale=1'>",
    f"<title>Meine Angebote</title><style>{CSS}</style>",
    "<h1>⚡ Meine Angebote</h1>",
    f"<div class='stand'>Stand: {jetzt}</div>",
    "<input id='q' placeholder='Suchen…'>",
    "<select id='s'>",
    "<option value='neu'>Neueste zuerst</option>",
    "<option value='billig'>Günstigste zuerst</option>",
    "<option value='teuer'>Teuerste zuerst</option>",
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
    "<button data-a='auktion'>Auktion</button></div>",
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
    seite.append("<div class='gitter'>")
    seite += [karte(a) for a in angebote.values()]
    seite.append("</div></section>")
seite.append(f"<script>{JS}</script>")

os.makedirs("_site", exist_ok=True)
with open("_site/index.html", "w", encoding="utf-8") as f:
    f.write("\n".join(seite))
with open("_site/stand.json", "w", encoding="utf-8") as f:
    json.dump(stand, f)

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
        for minuten in (10, 30, 60):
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
