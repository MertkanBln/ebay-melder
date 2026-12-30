// DealBär Wächter: schaut jede Minute nach neuen Angeboten und pusht sofort.
// Der Melder bei GitHub bleibt die Reserve und fragt über die Adresse dieses Wächters,
// was schon gemeldet wurde. Die Regeln (waechter.json) kommen fertig aus gemeinsam.py und melder.py.
const SEITE = 'https://mertkanbln.github.io/ebay-melder/';
const ROH = 'https://raw.githubusercontent.com/MertkanBln/ebay-melder/main/';
const EBAY = 'https://api.ebay.com/';
const HOECHSTENS = 10;        // Pushs auf einmal
const SCHLAF = [1, 6];        // in diesen Stunden stellt kaum jemand etwas ein
const LIMIT = 5000;           // eBay-Abfragen am Tag
const ANDERE = 70;            // geschätzte Abfragen je Stunde außerhalb des Wächters
const RESERVE = 50;           // Abfragen je Stunde für Webseite und Reserve-Melder

// ---------- Suchen ----------
export function leseProdukte(text) {
  const liste = [], schon = new Set();
  for (const zeile of text.replace(/^\uFEFF/, '').split(/\r?\n/)) {
    const alle = zeile.split('|').map(t => t.trim());
    if (!alle[0] || alle[0].startsWith('#')) continue;
    const modus = (alle.slice(1).find(t => t.startsWith('push=')) || 'push=alle').slice(5);
    const bis = +(alle.slice(1).find(t => /^bis=\d+(\.\d+)?$/.test(t)) || 'bis=0').slice(4);
    const teile = alle.filter(t => !/^(push|bis)=/.test(t));
    let begriff = teile[1] && !teile[1].startsWith('https://') ? teile[1] : teile[0];
    if (!begriff.includes('(')) begriff = begriff.replace(/pok[eé]mon/gi, '(Pokemon,Pokémon)');
    begriff = begriff.slice(0, 100);
    if (!schon.has(begriff)) { schon.add(begriff); liste.push({ name: teile[0], begriff, modus, bis }); }
  }
  // wie im Melder gilt für doppelte Namen die letzte Push-Auswahl
  const modi = {}, grenzen = {};
  for (const p of liste) { if (p.modus != 'alle') modi[p.name] = p.modus; if (p.bis) grenzen[p.name] = p.bis; }
  return liste.slice(0, 12).map(p => ({ ...p, modus: modi[p.name] || 'alle', bis: grenzen[p.name] || 0 }));
}

const gruppen = b => (b.match(/\([^)]*\)|\S+/g) || []).map(t => t.replace(/^\(|\)$/g, '').split(',').map(x => x.trim()));
const alsText = g => g.map(w => (w.length > 1 ? `(${w.join(',')})` : w[0])).join(' ');
const gleich = (a, b) => a.length == b.length && a.every((x, i) => x.toLowerCase() == b[i].toLowerCase());

// "Knock Out" und "Knockout": beides findet (Knockout,Knock), geprüft wird danach am Titel
function gelenk(a, b) {
  if (a.length != b.length + 1) return null;
  for (let i = 0; i < b.length; i++) {
    if (a[i].length > 1 || a[i + 1].length > 1 || b[i].length > 1) continue;
    const rest = [...a.slice(0, i), ...a.slice(i + 2)], ohne = b.filter((_, k) => k != i);
    if ((a[i][0] + a[i + 1][0]).toLowerCase() == b[i][0].toLowerCase() && rest.every((w, k) => gleich(w, ohne[k])))
      return [...b.slice(0, i), [b[i][0], a[i][0]], ...b.slice(i + 1)];
  }
  return null;
}

function vereint(a, b) {
  if (a.length != b.length) return null;
  const anders = a.map((w, i) => i).filter(i => !gleich(a[i], b[i]));
  if (anders.length != 1) return null;
  const i = anders[0];
  return [...a.slice(0, i), [...new Set([...a[i], ...b[i]])], ...a.slice(i + 1)];
}

/** Legt ähnliche Suchen zusammen, damit das Tageslimit für jede Minute reicht */
export function plane(produkte) {
  const plan = produkte.map(p => ({ g: gruppen(p.begriff), wer: [p], streng: false }));
  for (let i = 0; i < plan.length; i++) {
    for (let j = i + 1; j < plan.length; j++) {
      const a = plan[i], b = plan[j];
      const s = a.streng || b.streng ? null : gelenk(a.g, b.g) || gelenk(b.g, a.g);
      const neu = s || (a.streng || b.streng ? null : vereint(a.g, b.g));
      if (!neu || alsText(neu).length > 100) continue;
      plan[i] = { g: neu, wer: [...a.wer, ...b.wer], streng: !!s };
      plan.splice(j, 1);
      j = i;
    }
  }
  return plan.map(p => ({ q: alsText(p.g), wer: p.wer, streng: p.streng }));
}

const norm = t => ' ' + t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9ß]+/g, ' ').trim() + ' ';

/** Zu welchem Produkt gehört das Angebot? null, wenn nur die breitere Suche es gefunden hat */
export function gehoertZu(titel, auftrag) {
  const t = norm(titel);
  const punkte = auftrag.wer.map(p => {
    const g = gruppen(p.begriff);
    return g.filter(w => w.some(x => t.includes(norm(x).trimEnd()))).length / g.length;
  });
  const voll = punkte.indexOf(1);
  if (voll >= 0) return auftrag.wer[voll];
  return auftrag.streng ? null : auftrag.wer[punkte.indexOf(Math.max(...punkte))];
}

// ---------- Regeln aus Python übernehmen ----------
const B = '[\\p{L}\\p{N}_]';
const muster = s => new RegExp(s.replace(/\\b/g, `(?:(?<=${B})(?!${B})|(?<!${B})(?=${B}))`).replace(/\\w/g, B), 'iu');

export function regeln(roh) {
  return { ...roh, unsicherR: muster(roh.unsicher), ausblendenR: roh.ausblenden.map(muster), fuellS: new Set(roh.fuell),
    namenL: Object.keys(roh.namen) };
}

const wortform = t => ' ' + t.toLowerCase().replaceAll('é', 'e').replace(/[^a-z0-9äöüß]+/g, ' ').trim() + ' ';
const alle = (t, a, b) => t.split(a).join(b);

/** Cardmarket-Trend in Cent, gleiche Regeln wie cm_produkt in gemeinsam.py */
export function cmProdukt(titel, R) {
  const N = R.namen, hol = n => (n in N ? N[n] : null);
  const ohne = titel.replace(new RegExp(`(?<!${B})\\d{1,2}\\s?x?\\s?(booster|boosterpacks?|packs?|karten)(?!${B})(?![\\s-]*(box|display|bundle))`, 'giu'), ' ');
  if (R.unsicherR.test(ohne)) return null;
  let t = wortform(titel);
  for (const [d, e] of Object.entries({ ...R.sets, ...R.figuren })) t = alle(t, ` ${d} `, ` ${e} `);
  t = alle(alle(t, ' karmesin und purpur ', ' scarlet violet '), ' schwert und schild ', ' sword shield ');
  t = alle(alle(t, ' kollektion ', ' collection '), ' knockout ', ' knock out ');
  t = alle(t, ' tinbox ', ' tin box ');
  const hat = w => t.includes(` ${w} `);
  if (hat('knock out') && hat('collection')) {
    if (hat('display') || hat('karton')) return null;
    if (/ 30( jahre| jahr|th| jubiläum) /.test(t)) return hol('30th celebration knock out collection');
    const f = R.namenL.filter(n => ` ${n} `.includes(' knock out collection ') && !n.includes('version') && !n.includes('coin')
      && hat(n.includes('collection ') ? n.slice(n.indexOf('collection ') + 11) : n));
    return f.length == 1 ? N[f[0]] : null;
  }
  const tins = ['cinderace', 'rillaboom', 'inteleon'];
  for (const figur of tins) {
    if (hat(figur) && hat('tin')) {
      const v = hat('v') || hat('galar partners') || hat('galar partner');
      return v && tins.filter(hat).length == 1 ? hol(`galar partners tin ${figur} v tin`) : null;
    }
  }
  const display = hat('display') || hat('booster box') || hat('boosterbox');
  const trainer = hat('trainer box') || hat('etb') || hat('ttb');
  if (display == trainer) return null;
  const ende = display ? ' booster box' : ' elite trainer box';
  const funde = R.namenL.filter(n => n.endsWith(ende)).map(n => n.slice(0, -ende.length)).filter(hat);
  let genau = funde.filter(n => !R.reihen.includes(n)), name;
  if (genau.length > 1) genau = genau.filter(n => !genau.some(m => n != m && m.includes(n)));
  if (genau.length == 1) name = genau[0];
  else if (!genau.length && funde.length == 1 && t.trim().split(/\s+/).every(w => R.fuellS.has(w))) name = funde[0];
  else return null;
  if (trainer) return hol(name + ende);
  const klein = / (18|18er|18x) /.test(t), gross = / (36|36er|36x) /.test(t);
  return klein == gross ? null : hol(name + ende + (klein ? ' 18 boosters' : ''));
}

const geld = w => w.toFixed(2).replace('.', ',') + ' €';
const kosten = a => (a.shippingOptions || []).filter(o => o.shippingCost?.value != null && (o.shippingCost.currency || 'EUR') == 'EUR')
  .map(o => +o.shippingCost.value);
const istAuktion = a => (a.buyingOptions || []).includes('AUCTION');
const gesamt = a => { const k = kosten(a); return +((a.currentBidPrice || a.price || {}).value || 0) + (k.length ? Math.min(...k) : 0); };
export const unpassend = (titel, R) => R.ausblendenR.some(m => m.test(titel));

/** [Cardmarket, gesamt, Deal] oder null, wenn unklar */
export function vergleich(a, R) {
  if (a.itemGroupType || a.itemGroupHref || a.priceDisplayCondition) return null;
  const cent = cmProdukt(a.title, R);
  if (!cent || !kosten(a).length) return null;
  const wert = cent / 100, g = gesamt(a), auktion = istAuktion(a), q = g / wert;
  if (q > 4 || (!auktion && q < 0.4)) return null;
  const neu = String(a.conditionId || '1000').startsWith('1');
  return [wert, g, !auktion && neu && q >= 0.4 && q <= 1 - R.deal];
}

export function beschreibe(name, a, R) {
  const auktion = istAuktion(a), wert = +(((auktion && a.currentBidPrice) || a.price || {}).value || 0), k = kosten(a);
  let titel, zeile;
  if (k.length) {
    const porto = Math.min(...k);
    titel = `${name}: ${geld(wert + porto)} gesamt`;
    zeile = porto ? `${geld(wert)} + ${geld(porto)} Versand` : 'Versand gratis';
  } else { titel = `${name}: ${geld(wert)}`; zeile = 'Versand: siehe eBay'; }
  let art = 'Sofort-Kauf';
  if (auktion) {
    art = 'Auktion';
    if (a.itemEndDate) {
      const f = Object.fromEntries(new Intl.DateTimeFormat('de-DE', { timeZone: 'Europe/Berlin', day: '2-digit', month: '2-digit',
        hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(new Date(a.itemEndDate)).map(p => [p.type, p.value]));
      art += ` bis ${f.day}.${f.month}., ${f.hour}:${f.minute} Uhr`;
    }
  }
  let text = `${a.title}\n${zeile}\n${art}`;
  const v = vergleich(a, R);
  if (v) {
    const [cm, g, deal] = v, weniger = cm - g;
    if (deal) { titel = `🔥 ${geld(weniger)} unter Cardmarket`; text = `${a.title}\n${geld(g)} gesamt · Cardmarket ${geld(cm)}\n${art}`; }
    else if (auktion && weniger > 0) text += `\nGebot gerade ${geld(weniger)} unter Cardmarket`;
    else text += `\n${geld(Math.abs(weniger))} ${weniger > 0 ? 'unter' : 'über'} Cardmarket`;
  }
  const land = a.itemLocation?.country;
  if (land) text += `\n📍 ${R.laender[land] || land}`;
  return [titel, text];
}

// ---------- Zeit und Tempo ----------
const berlin = ms => { const [h, m] = new Date(ms).toLocaleTimeString('de-DE', { timeZone: 'Europe/Berlin', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).split(':'); return +h * 60 + +m; };

export function istRuhe(text, ms) {
  const t = text.replace(/^\uFEFF/, '').split(/\r?\n/).filter(z => !z.trimStart().startsWith('#')).join(' ');
  const z = [...t.matchAll(/(\d{1,2})(?::(\d{2}))?/g)].map(m => (+m[1] % 24) * 60 + +(m[2] || 0));
  if (/aus/i.test(t) || z.length < 2 || z[0] == z[1]) return false;
  const jetzt = berlin(ms), [von, bis] = z;
  return von < bis ? von <= jetzt && jetzt < bis : jetzt >= von || jetzt < bis;
}

const schlaeft = (ruhe, ms) => { const h = Math.floor(berlin(ms) / 60); return (h >= SCHLAF[0] && h < SCHLAF[1]) || istRuhe(ruhe, ms); };

/** Minuten bis zur nächsten Suche: so schnell wie möglich, ohne das Tageslimit zu reißen */
export function takt(rest, suchen, ruhe, ms) {
  if (istRuhe(ruhe, ms)) return 5;
  if (!rest) return schlaeft(ruhe, ms) ? 5 : 2;
  let wach = 0;
  const stunden = Math.max(0, (rest.bis - ms) / 36e5);
  // nachts nur dann jede Minute, wenn es bis zur neuen Zählung für alles reicht
  if (schlaeft(ruhe, ms)) return rest.uebrig - 100 - stunden * RESERVE >= stunden * 60 * suchen ? 1 : 5;
  for (let h = 0; h < stunden; h += 0.5) if (!schlaeft(ruhe, ms + h * 36e5)) wach += Math.min(0.5, stunden - h);
  const frei = rest.uebrig - 100 - stunden * RESERVE - (stunden - wach) * 12 * suchen;
  return [1, 2, 3, 5, 10].find(m => frei >= wach * (60 / m) * suchen) || 15;
}

/** eBays Zähler bleibt manchmal nach dem Tageswechsel stehen. Dann wird selbst gerechnet.
    alt = letzter hängender Stand {wert, bis}, eigene = Suchen des Wächters an diesem eBay-Tag */
export function echterRest(roh, alt, eigene, ms) {
  if (roh?.uebrig == null || !roh.bis) return { rest: null, haengt: null };
  const h = Math.min(24, Math.max(0, 24 - (roh.bis - ms) / 36e5));
  const unmoeglich = LIMIT - roh.uebrig > 400 + h * 400; // so viel kann heute noch nicht verbraucht sein
  const steht = alt && alt.wert == roh.uebrig && Math.abs(alt.bis - roh.bis) < 36e5;
  const selbst = Math.max(0, Math.round(LIMIT - eigene - h * ANDERE));
  const zuviel = roh.uebrig > selbst + 700; // hängt zu weit oben, würde das Limit reißen
  if (!unmoeglich && !steht && !zuviel) return { rest: roh, haengt: null };
  return { rest: { bis: roh.bis, uebrig: selbst }, haengt: { wert: roh.uebrig, bis: roh.bis } };
}

// ---------- Speicher ----------
async function speicher(db) {
  await db.batch([
    db.prepare('CREATE TABLE IF NOT EXISTS gesehen (id TEXT PRIMARY KEY, zeit INTEGER, art TEXT)'),
    db.prepare('CREATE INDEX IF NOT EXISTS nach_art ON gesehen (art, zeit)'),
    db.prepare('CREATE TABLE IF NOT EXISTS merk (k TEXT PRIMARY KEY, v TEXT)'),
  ]);
}
const merke = (db, k, v) => db.prepare('INSERT INTO merk VALUES (?1, ?2) ON CONFLICT(k) DO UPDATE SET v = ?2').bind(k, typeof v == 'string' ? v : JSON.stringify(v)).run();
const setzeArt = (db, ids, art) => ids.length ? db.prepare('UPDATE gesehen SET art = ?1 WHERE id IN (SELECT value FROM json_each(?2))').bind(art, JSON.stringify(ids)).run() : null;

async function text(url) {
  const a = await fetch(url, { cf: { cacheTtl: 0 }, signal: AbortSignal.timeout(10000) });
  if (!a.ok) throw new Error(`${a.status} ${new URL(url).pathname}`);
  return a.text();
}

async function holeToken(env, M, jetzt) {
  if (M.token && M.token.bis > jetzt) return M.token.t;
  const a = await fetch(EBAY + 'identity/v1/oauth2/token', {
    method: 'POST', signal: AbortSignal.timeout(15000),
    headers: { Authorization: 'Basic ' + btoa(`${env.EBAY_APP_ID.trim()}:${env.EBAY_CERT_ID.trim()}`), 'Content-Type': 'application/x-www-form-urlencoded' },
    body: 'grant_type=client_credentials&scope=' + encodeURIComponent('https://api.ebay.com/oauth/api_scope'),
  });
  if (!a.ok) throw new Error(`eBay-Anmeldung ${a.status}`);
  const j = await a.json();
  M.token = { t: j.access_token, bis: jetzt + (j.expires_in - 300) * 1000 };
  await merke(env.DB, 'token', M.token);
  return j.access_token;
}

async function holeRest(token) {
  try {
    const a = await fetch(EBAY + 'developer/analytics/v1_beta/rate_limit/?api_name=browse&api_context=buy',
      { headers: { Authorization: 'Bearer ' + token }, signal: AbortSignal.timeout(10000) });
    const r = (await a.json()).rateLimits.flatMap(l => l.resources).find(x => x.name == 'buy.browse').rates[0];
    return { uebrig: +r.remaining, bis: Date.parse(r.reset) };
  } catch { return null; }
}

async function suche(token, q) {
  const u = new URLSearchParams({ q, sort: 'newlyListed', limit: 100, filter: 'buyingOptions:{FIXED_PRICE|AUCTION}' });
  const a = await fetch(EBAY + 'buy/browse/v1/item_summary/search?' + u, { signal: AbortSignal.timeout(20000), headers: {
    Authorization: 'Bearer ' + token, 'X-EBAY-C-MARKETPLACE-ID': 'EBAY_DE', 'X-EBAY-C-ENDUSERCTX': 'contextualLocation=country%3DDE%2Czip%3D10115' } });
  if (!a.ok) throw Object.assign(new Error(`eBay-Suche ${a.status}`), { code: a.status });
  return (await a.json()).itemSummaries || [];
}

async function push(env, titel, message, a) {
  const kopf = { 'Content-Type': 'application/json' };
  if (env.NTFY_TOKEN) kopf.Authorization = 'Bearer ' + env.NTFY_TOKEN.trim();
  const n = { topic: env.NTFY_TOPIC.trim(), title: titel, message };
  if (a?.itemWebUrl) n.click = a.itemWebUrl;
  if (a?.image?.imageUrl) { n.attach = a.image.imageUrl; n.filename = 'bild.jpg'; }
  try {
    const r = await fetch('https://ntfy.sh/', { method: 'POST', headers: kopf, body: JSON.stringify(n), signal: AbortSignal.timeout(10000) });
    return r.ok ? 0 : r.status;
  } catch { return 599; }
}

/** Regeln und Preise von der Webseite, bei Störung der letzte Stand */
async function holeRegeln(db, jetzt) {
  try {
    const roh = await text(`${SEITE}waechter.json?t=${Math.floor(jetzt / 600000)}`), R = regeln(JSON.parse(roh));
    await merke(db, 'regeln', roh);
    return R;
  } catch (f) {
    const alt = await db.prepare("SELECT v FROM merk WHERE k = 'regeln'").first('v');
    if (!alt) throw f;
    return regeln(JSON.parse(alt));
  }
}

// ---------- Eine Runde ----------
export async function runde(env, jetzt = Date.now()) {
  const db = env.DB;
  await speicher(db);
  // Nie zwei Runden gleichzeitig, sonst klingelt es doppelt
  const frei = await db.prepare("INSERT INTO merk VALUES ('laeuft', ?1) ON CONFLICT(k) DO UPDATE SET v = ?1 WHERE CAST(v AS INTEGER) < ?2")
    .bind(String(jetzt + 90000), jetzt).run();
  if (!frei.meta.changes) return 'läuft noch';
  try { return await pruefe(env, db, jetzt); }
  finally { await merke(db, 'laeuft', '0'); }
}

async function pruefe(env, db, jetzt) {
  const M = {};
  for (const { k, v } of (await db.prepare("SELECT k, v FROM merk WHERE k != 'regeln'").all()).results) { try { M[k] = JSON.parse(v); } catch { M[k] = v; } }
  if (M.naechste > jetzt + 20000) return 'Pause';

  // Suchen und Ruhe wie in der App eingestellt, bei Störung gilt der letzte Stand
  let K = M.konfig;
  try {
    const t = Math.floor(jetzt / 60000);
    const [produkte, ruhe] = await Promise.all([text(`${ROH}produkte.txt?t=${t}`), text(`${ROH}ruhe.txt?t=${t}`)]);
    if (!K || K.produkte != produkte || K.ruhe != ruhe) await merke(db, 'konfig', K = { produkte, ruhe });
  } catch (f) { if (!K) throw f; }
  const plan = plane(leseProdukte(K.produkte)), ruhe = istRuhe(K.ruhe, jetzt);
  if (!plan.length) return 'keine Suchen';

  const token = await holeToken(env, M, jetzt);
  if (!(M.rest?.um > jetzt - 20 * 60000)) {
    const r = await holeRest(token);
    M.rest = r ? { ...r, um: jetzt } : { um: jetzt };
    await merke(db, 'rest', M.rest);
  }
  // eigene Suchen seit eBays Tageswechsel mitzählen, beim allerersten Mal vorsichtig schätzen
  const bis = M.rest.bis || M.zaehler?.bis || 0;
  let zaehler = M.zaehler;
  if (!zaehler) zaehler = { bis, n: bis ? Math.round(Math.min(24, Math.max(0, 24 - (bis - jetzt) / 36e5)) * 60 * plan.length) : 0 };
  else if (Math.abs(zaehler.bis - bis) > 36e5) zaehler = { bis, n: 0 };
  zaehler.n += plan.length;
  await merke(db, 'zaehler', zaehler);
  const { rest, haengt } = echterRest(M.rest, M.haengt, zaehler.n, jetzt);
  if (JSON.stringify(haengt) != JSON.stringify(M.haengt ?? null)) await merke(db, 'haengt', haengt);
  // Sagt eBay selbst "zu viele Abfragen", gilt eine halbe Stunde lang der langsame Takt
  let minuten = M.sperre > jetzt ? 15 : takt(rest, plan.length, K.ruhe, jetzt);

  let fehler = '';
  const antworten = await Promise.all(plan.map(p => suche(token, p.q).catch(f => { fehler = f.message; if (f.code == 401) M.weg = 1; if (f.code == 429) M.zuviel = 1; return null; })));
  if (M.zuviel) {
    minuten = 15;
    await merke(db, 'sperre', String(jetzt + 30 * 60000));
    await merke(db, 'naechste', String(jetzt + minuten * 60000));
  }
  if (M.weg) await merke(db, 'token', { bis: 0 });
  if (antworten.every(a => !a)) throw new Error(fehler);

  // Jede eBay-Suche beim ersten Mal nur merken, nicht melden
  const bekannt = new Set(M.suchen || []), da = new Map();
  let erste = 0;
  for (const [i, liste] of antworten.entries()) {
    if (!liste) continue;
    const zu = liste.map(a => [a, gehoertZu(a.title, plan[i])]).filter(x => x[1]);
    const alt = zu.filter(([, p]) => !bekannt.has(p.begriff)).map(([a]) => a.itemId);
    if (alt.length) {
      await db.prepare("INSERT OR IGNORE INTO gesehen SELECT value, ?1, 'start' FROM json_each(?2)").bind(jetzt, JSON.stringify(alt)).run();
      erste += alt.length;
    }
    for (const [a, p] of zu) if (!da.has(a.itemId)) da.set(a.itemId, [a, p]);
    plan[i].wer.forEach(p => bekannt.add(p.begriff));
  }
  const suchen = [...bekannt].filter(b => plan.some(p => p.wer.some(x => x.begriff == b)));
  if (JSON.stringify(suchen) != JSON.stringify(M.suchen)) await merke(db, 'suchen', suchen);

  // Nur wirklich neue Nummern kommen zurück. "offen" heißt: noch nicht gemeldet.
  await db.prepare("INSERT OR IGNORE INTO gesehen SELECT value, ?1, 'offen' FROM json_each(?2)").bind(jetzt, JSON.stringify([...da.keys()])).run();
  const offen = (await db.prepare("SELECT id, zeit FROM gesehen WHERE art = 'offen'").all()).results;
  // Nach 5 Minuten ohne Erfolg übernimmt der Melder bei GitHub
  await setzeArt(db, offen.filter(o => o.zeit < jetzt - 5 * 60000).map(o => o.id), 'reserve');
  let neu = offen.filter(o => o.zeit >= jetzt - 5 * 60000 && da.has(o.id)).map(o => da.get(o.id));

  let gesendet = 0;
  if (neu.length) {
    if (ruhe) await setzeArt(db, neu.map(([a]) => a.itemId), 'nacht'); // die Morgen-Zusammenfassung macht der Melder
    else {
      const R = await holeRegeln(db, jetzt);
      const deal = a => !!vergleich(a, R)?.[2];
      const still = neu.filter(([a, p]) => unpassend(a.title, R) || p.modus == 'aus' || (p.bis && gesamt(a) > p.bis + 0.001) || (p.modus == 'deals' && !deal(a)));
      await setzeArt(db, still.map(([a]) => a.itemId), 'still');
      neu = neu.filter(x => !still.includes(x)).sort((x, y) => deal(y[0]) - deal(x[0]));
      for (const [a, p] of neu.slice(0, HOECHSTENS)) {
        const code = await push(env, ...beschreibe(p.name, a, R), a);
        if (code) { fehler = `ntfy ${code}`; break; }
        await setzeArt(db, [a.itemId], 'push');
        gesendet++;
      }
      const viele = neu.slice(HOECHSTENS);
      if (viele.length && gesendet == HOECHSTENS && !await push(env, 'Noch mehr', `${viele.length} weitere neue Angebote.`, { itemWebUrl: SEITE }))
        await setzeArt(db, viele.map(([a]) => a.itemId), 'push');
    }
  }
  if (!M.begruesst && !fehler && !await push(env, '🛡️ Wächter ist aktiv', `Ich schaue jetzt ${minuten == 1 ? 'jede Minute' : `alle ${minuten} Minuten`} nach neuen Angeboten.`, { itemWebUrl: SEITE }))
    await merke(db, 'begruesst', '1');
  if (!(M.putzen > jetzt - 864e5)) {
    await db.prepare('DELETE FROM gesehen WHERE id IN (SELECT id FROM gesehen ORDER BY zeit DESC LIMIT -1 OFFSET 20000)').run();
    await merke(db, 'putzen', String(jetzt));
  }
  await merke(db, 'naechste', String(jetzt + minuten * 60000));
  await merke(db, 'stand', { zeit: Math.floor(jetzt / 1000), takt: minuten, suchen: plan.length, uebrig: rest?.uebrig ?? null, geschaetzt: !!haengt, fehler });
  return `${neu.length} neu, ${gesendet} gemeldet, ${erste} gemerkt, alle ${minuten} Min${fehler ? ', ' + fehler : ''}`;
}

export default {
  async scheduled(ereignis, env) {
    try { console.log(await runde(env)); }
    catch (f) { console.log('Fehler:', f.message); await merke(env.DB, 'fehler', { um: Math.floor(Date.now() / 1000), text: f.message }).catch(() => {}); }
  },
  // Nur lesen: Lebenszeichen und Artikelnummern für den Melder, keine Schlüssel, keine Titel
  async fetch(anfrage, env) {
    await speicher(env.DB);
    const M = Object.fromEntries((await env.DB.prepare("SELECT k, v FROM merk WHERE k IN ('stand', 'fehler')").all()).results.map(r => [r.k, JSON.parse(r.v)]));
    const kopf = { 'Access-Control-Allow-Origin': '*', 'Cache-Control': 'no-store' };
    if (new URL(anfrage.url).pathname == '/stand.json') {
      const ids = (await env.DB.prepare("SELECT id FROM gesehen WHERE art IN ('push', 'still') AND zeit > ?1 ORDER BY zeit DESC LIMIT 3000").bind(Date.now() - 3 * 864e5).all()).results.map(r => r.id);
      return Response.json({ ...(M.stand || { zeit: 0 }), ids }, { headers: kopf });
    }
    const s = M.stand, alt = s ? Math.round(Date.now() / 1000 - s.zeit) : 0, gut = s && alt < s.takt * 60 + 240;
    const satz = !s ? 'Der Wächter startet gerade. Das kann bis zu 10 Minuten dauern.'
      : gut ? `Alles läuft. Letzte Prüfung vor ${alt < 90 ? alt + ' Sekunden' : Math.round(alt / 60) + ' Minuten'}, geprüft wird ${s.takt == 1 ? 'jede Minute' : `alle ${s.takt} Minuten`}.`
      : 'Die letzte Prüfung ist zu lange her. Der Melder bei GitHub übernimmt solange.';
    const grund = !gut && M.fehler ? `<p>Letzter Fehler: ${M.fehler.text.replace(/[<&]/g, '')}</p>` : '';
    return new Response(`<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="robots" content="noindex"><title>DealBär Wächter</title><body style="margin:0;padding:32px 20px;background:#0e1117;color:#eef;font:18px/1.5 -apple-system,sans-serif"><h1 style="color:#ffcb05">🛡️ DealBär Wächter</h1><p>${satz}</p>${grund}</body></html>`,
      { headers: { ...kopf, 'Content-Type': 'text/html; charset=utf-8' } });
  },
};
