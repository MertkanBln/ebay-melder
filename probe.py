# Einmaliger Test der eBay-Bildersuche. Titel stehen nur verschlüsselt im Protokoll.
import base64, json, os, urllib.parse, urllib.request, urllib.error
def abruf(u,d=None,k={}):
    return urllib.request.urlopen(urllib.request.Request(u,data=d,headers=k),timeout=40).read()
p=os.environ["EBAY_APP_ID"].strip()+":"+os.environ["EBAY_CERT_ID"].strip()
t=json.loads(abruf("https://api.ebay.com/identity/v1/oauth2/token",urllib.parse.urlencode({"grant_type":"client_credentials","scope":"https://api.ebay.com/oauth/api_scope"}).encode(),{"Authorization":"Basic "+base64.b64encode(p.encode()).decode(),"Content-Type":"application/x-www-form-urlencoded"}))["access_token"]
K={"Authorization":"Bearer "+t,"X-EBAY-C-MARKETPLACE-ID":"EBAY_DE","X-EBAY-C-ENDUSERCTX":"contextualLocation=country%3DDE%2Czip%3D10115","Content-Type":"application/json"}
B="https://api.ebay.com/buy/browse/v1/item_summary/"
F="buyingOptions:{FIXED_PRICE|AUCTION}"
Q={"ko":"(Pokemon,Pokémon) Knock Out (Kollektion,Collection)","lib":"(Cinderace,Liberlo) (Tin,Tinbox)","gor":"(Rillaboom,Gortrom) (Tin,Tinbox)","int":"(Inteleon,Intelleon) (Tin,Tinbox)"}
aus={}
def kurz(l): return [[a["itemId"].split("|")[1],a["title"],a.get("price",{}).get("value"),a.get("itemLocation",{}).get("country"),a.get("itemCreationDate"),a.get("leafCategoryIds")] for a in l]
def bild(b,**w):
    try:
        r=json.loads(abruf(B+"search_by_image?"+urllib.parse.urlencode({"limit":100,"filter":F,**w}),json.dumps({"image":base64.b64encode(b).decode()}).encode(),K))
        return r.get("total"),r.get("itemSummaries",[]),r.get("warnings")
    except urllib.error.HTTPError as f: return "HTTP",[],[f.code,f.read()[:300].decode("utf8","replace")]
for n,q in Q.items():
    r=json.loads(abruf(B+"search?"+urllib.parse.urlencode({"q":q,"limit":100,"filter":F}),k=K)); l=r.get("itemSummaries",[])
    print(n,"Text",r.get("total"),len(l)); aus[n]={"text":kurz(l)}
    ids={a["itemId"] for a in l}; kat=max({c for a in l for c in a.get("leafCategoryIds",[])} or {""},key=lambda c:sum(c in a.get("leafCategoryIds",[]) for a in l))
    fotos=[a["image"]["imageUrl"] for a in l if a.get("image")][:2]
    for i,f in enumerate(fotos):
        try: b=abruf(f)
        except Exception as e: print("Bild",repr(e)[:80]); continue
        for v,w in ({"best":{}, "neu":{"sort":"newlyListed"},"kat":{"category_ids":kat}} if i==0 else {"best":{}}).items():
            z,m,h=bild(b,**w); print(n,i,v,"gesamt",z,"geladen",len(m),"auch in Text",len({a["itemId"] for a in m}&ids),"DE",sum(a.get("itemLocation",{}).get("country")=="DE" for a in m),"Hinweis",str(h)[:300])
            aus[n][f"{v}{i}"]=kurz(m)
r=json.loads(abruf("https://api.ebay.com/developer/analytics/v1_beta/rate_limit/",k=K))
for l in r["rateLimits"]:
    for x in l["resources"]:
        if "browse" in x["name"]: print(x["name"],x["rates"])
open("/tmp/a","wb").write(json.dumps(aus,ensure_ascii=False).encode())
os.system("openssl rand -hex 32 > /tmp/s; gzip -c /tmp/a | openssl enc -aes-256-cbc -pbkdf2 -pass file:/tmp/s -out /tmp/e; openssl pkeyutl -encrypt -pubin -inkey p.pem -in /tmp/s -out /tmp/se")
print("SCHL",base64.b64encode(open("/tmp/se","rb").read()).decode())
e=base64.b64encode(open("/tmp/e","rb").read()).decode()
for i in range(0,len(e),3000): print("DAT",e[i:i+3000])
