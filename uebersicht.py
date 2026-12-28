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
border:1px solid #2a3040;border-radius:14px;color:#eef;text-decoration:none}
.k img{width:100%;aspect-ratio:1;object-fit:contain;background:#fff}
.k div{padding:10px}
.k div div{padding:0}
.t{font-size:13px;line-height:1.35;height:4em;overflow:hidden}
.p{font-size:18px;font-weight:700;margin:6px 0}
.a{font-size:11px;padding:3px 8px;border-radius:99px;background:#1f6f4a}
.a.auktion{background:#a34a12}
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
document.querySelectorAll('button').forEach(b=>b.onclick=()=>{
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
"""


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
    return "".join([
        f"<a class='k' href='{link}' data-t='{titel.lower()}'",
        f" data-a='{art}' data-p='{wert}' data-d='{datum}'>",
        f"<img loading='lazy' src='{bild}' alt=''>",
        f"<div><div class='t'>{titel}</div>",
        f"<div class='p'>{euro} {waehrung}</div>",
        f"<span class='a {art}'>{text}</span></div></a>",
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
