/**
 * Journalytics Worker
 *
 * Schrijven (alleen de scraper, met zijn eigen wachtwoord):
 *   POST /ingest          de meest-gelezen-lijst van één bron
 *   POST /ingest/klaar    einde van een scrape-ronde: cache wordt geleegd
 *   POST /ingest/eigen    alle artikelen die op een eigen site staan (voor "wat wij missen")
 *   GET  /ingest/koppelstof?regio=west   koppen van concurrenten en van onszelf, voor de koppelaar
 *   POST /ingest/koppelingen             de uitkomst van de koppelaar
 *   GET  /ingest/kansstof?regio=west     wat er nu in de lijsten staat, om de kansenlijst uit te rekenen
 *   POST /ingest/kansen                  de uitgerekende kansenlijst van één regio
 *   GET  /ingest/rooster                 per bron de laatste poging, om te kiezen wat aan de beurt is
 *   GET  /ingest/archief                 wat er te archiveren valt; met ?ronde= of ?eigen=1 de rijen
 *   POST /ingest/archief                 tot welke dag het archief is bijgewerkt
 *   POST /ingest/uit                     welke bronnen met JL_UIT zijn uitgezet
 *   POST /ingest/alarm                   wat er te melden is; de workflow bewaking.yml vraagt dit op
 *
 * Inloggen (de site):
 *   POST /api/login       { wachtwoord } → { token, geldig_tot }
 *
 * Lezen (de site, alleen met een geldige inlog):
 *   GET /api/nu?regio=west            actuele lijst per bron, plus de vorige meting
 *   GET /api/missen?regio=west        verhalen van concurrenten met het best passende eigen artikel
 *   GET /api/patronen?regio=west      patronen over de bewaartermijn (elke nacht berekend)
 *   GET /api/status                   laatste rondes, databasegrootte, bronnen met een fout
 *   GET /api/sites                    alle bronnen met hun laatste resultaat
 *   GET /api/posities?site_id=...     verloop van één bron (&sinds=2026-12-01T00:00:00Z)
 *   GET /api/artikelen?id=1,2,3       artikelgegevens op id
 *
 * Opbouw: de buitenkant (de standaard-export) controleert wachtwoorden en wordt nooit gecachet.
 * De leesantwoorden komen uit `Data`, een aparte ingang met een cache ervoor. Die is alleen
 * van binnenuit te bereiken, dus de cache kan de inlog nooit omzeilen.
 *
 * "Wat wij missen": de scraper stuurt elke ronde de artikelen van de eigen sites, haalt daarna
 * de koppen op, zoekt bij elk verhaal van een concurrent het best passende eigen artikel
 * (koppelen.py) en stuurt de uitkomst terug. Het rekenwerk gebeurt dus niet in de Worker.
 *
 * Het archief: de scraper haalt elke afgeronde dag hier op en zet hem als CSV in een aparte
 * GitHub-repo (dagarchief.py). De Worker levert alleen de rijen, per ronde, zodat een antwoord
 * klein blijft. Een bron die in twee regio's op het bord staat (de WOS) komt als twee bronnen
 * binnen; het oordeel van de koppelaar is daarom per artikel én per regio.
 *
 * Elke nacht (cron) worden rijen ouder dan BEWAAR_DAGEN weggegooid en de patronen herberekend.
 * Elke tien minuten (cron) kijkt de bewaker of het tijd is voor een nieuwe ronde (bewaakRondes)
 * en of er iets mis is dat gemeld moet worden (bewaakAlarm, alarm.js).
 */

import { WorkerEntrypoint } from 'cloudflare:workers';
import { inNachtpauze, magStarten, volgendeRonde } from './klok.js';
import { opmaak as alarmOpmaak, plat, problemen as alarmProblemen, werkBij as alarmWerkBij } from './alarm.js';
// De regio's, één per omroep. De scraper leest hetzelfde bestand (regios.py) en de site vraagt
// ze hier op (/api/regios): een omroep toevoegen begint dus in regios.json.
import REGIO_LIJST from './regios.json';

const RONDE_PATROON = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;
const REGIOS = new Set(REGIO_LIJST.map((r) => r.id));
// Bronnen die op het bord staan maar geen ranglijst van lezers zijn: de eigen sites, en
// rubrieken die een redactie zelf vult ('trending'). Die tellen nergens mee als concurrent.
const GEEN_CONCURRENT = "('eigen', 'trending')";
// Voor foutmeldingen: "'west', 'rijnmond', ... of 'oost'"
const GEBRUIK_BEWAAR_DAGEN = 400;      // ruim een jaar, zodat een maand met dezelfde maand vorig jaar te vergelijken is
const REGIO_NAMEN = [...REGIOS].map((r) => `'${r}'`).join(', ').replace(/, ([^,]*)$/, ' of $1');
const D1_GRATIS_MAX_BYTES = 500 * 1024 * 1024;
const SESSIE_DAGEN = 30;
const MAX_INLOGPOGINGEN = 10;          // per adres per tien minuten
const PATRONEN_HOUDBAAR_UUR = 26;
const MISSEN_UREN = 24;                // hoe ver "wat wij missen" terugkijkt
const KOPPEL_UREN = 48;                // welke verhalen van concurrenten de koppelaar bekijkt
const EIGEN_DAGEN = 12;                // welke eigen artikelen daarbij meedoen
const OORDELEN = new Set(['gehad', 'twijfel', 'gemist']);

// Voor de cache vóór `Data`: bewaren tot de volgende ronde hem leegt, hooguit 3 uur.
const CACHE_KOPPEN = {
  'Cache-Control': 'public, max-age=10800',
  'Cache-Tag': 'data',
};

const CORS_KOPPEN = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
  'Access-Control-Allow-Headers': 'Authorization, Content-Type',
  'Access-Control-Max-Age': '86400',
};

// Welke zoekparameters een leespad kent. Al het andere wordt weggelaten, zodat dezelfde
// vraag altijd dezelfde cachesleutel geeft.
const LEESPADEN = {
  '/api/nu': ['regio'],
  '/api/missen': ['regio'],
  '/api/kansen': ['regio'],
  '/api/patronen': ['regio'],
  '/api/status': [],
  '/api/regios': [],
  '/api/sites': [],
  '/api/posities': ['site_id', 'sinds'],
  '/api/verloop': ['id'],
  '/api/gepubliceerd': ['regio'],
  '/api/artikelen': ['id'],
};

/* ───────────────────────── de gecachete binnenkant ───────────────────────── */

export class Data extends WorkerEntrypoint {
  async fetch(request) {
    return leesAntwoord(this.env, new URL(request.url));
  }

  async leegCache() {
    try {
      if (this.ctx.cache && typeof this.ctx.cache.purge === 'function') {
        await this.ctx.cache.purge({ purgeEverything: true });
        return true;
      }
    } catch (e) {
      console.error('Cache legen mislukt:', e);
    }
    return false;
  }
}

/* ───────────────────────── de buitenkant ───────────────────────── */

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const pad = url.pathname.replace(/\/+$/, '') || '/';
    try {
      if (request.method === 'OPTIONS') return antwoord(null, 204);

      if (pad === '/ingest/koppelstof') {
        if (request.method !== 'GET') return fout(405, 'Gebruik GET.');
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        return await koppelstof(env, url);
      }

      if (pad === '/ingest/kansstof') {
        if (request.method !== 'GET') return fout(405, 'Gebruik GET.');
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        return await kansstof(env, url);
      }

      if (pad === '/ingest/rooster') {
        if (request.method !== 'GET') return fout(405, 'Gebruik GET.');
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        const rijen = await env.DB.prepare('SELECT site_id, laatste_poging FROM sites').all();
        return antwoord({
          laatste: Object.fromEntries(rijen.results.map((r) => [r.site_id, r.laatste_poging])),
        });
      }

      if (pad === '/ingest/archief' && request.method === 'GET') {
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        return await archiefstof(env, url);
      }

      if (pad in SCHRIJFPADEN) {
        if (request.method !== 'POST') return fout(405, 'Gebruik POST.');
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        const data = await leesJson(request);
        if (!data) return fout(400, 'Ongeldige JSON.');
        // Elke schrijvende functie telt wat D1 als geschreven rijen meldt (zie tel). De scraper
        // telt de koppen van één ronde op en geeft het totaal mee met /ingest/klaar.
        const geteld = metTeller(env);
        const uit = await SCHRIJFPADEN[pad](geteld, ctx, data);
        try {
          uit.headers.set(GESCHREVEN_KOP, String(geteld.teller.n));
        } catch (e) { /* de telling mag het opslaan nooit breken */ }
        return uit;
      }

      if (pad === '/api/login') {
        if (request.method !== 'POST') return fout(405, 'Gebruik POST.');
        return await login(request, env);
      }

      if (pad === '/api/gebruik') {
        if (request.method !== 'POST') return fout(405, 'Gebruik POST.');
        const nietBinnen = await controleerSessie(request, env);
        if (nietBinnen) return nietBinnen;
        return await meldGebruik(request, env);
      }

      if (pad === '/') {
        return antwoord({ naam: 'Journalytics', uitleg: 'Deze dienst hoort bij journalytics.nl.' });
      }
      if (pad === '/robots.txt') {
        return new Response(ROBOTS_TXT, {
          headers: { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'public, max-age=86400', ...ROBOTS_KOP },
        });
      }

      if (!(pad in LEESPADEN)) return fout(404, 'Dit pad bestaat niet.');
      if (request.method !== 'GET' && request.method !== 'HEAD') return fout(405, 'Gebruik GET.');

      const nietBinnen = await controleerSessie(request, env);
      if (nietBinnen) return nietBinnen;

      const binnen = await lees(env, ctx, pad, url);
      // Naar buiten toe nooit deelbaar cachen: het antwoord hoort bij een ingelogde bezoeker.
      return new Response(binnen.body, {
        status: binnen.status,
        headers: {
          ...CORS_KOPPEN,
          'Content-Type': binnen.headers.get('Content-Type') || 'application/json; charset=utf-8',
          'Cache-Control': binnen.ok ? 'private, max-age=30' : 'no-store',
        },
      });
    } catch (e) {
      console.error(e);
      return fout(500, `Er ging iets mis: ${e.message}`);
    }
  },

  async scheduled(controller, env, ctx) {
    // Twee klokken (wrangler.toml): elke tien minuten de bewaker die rondes start, en één keer
    // per nacht het opschonen.
    if (controller.cron === BEWAKER_CRON) {
      // Eerst rondes starten, dan kijken of er iets te melden is. Het een mag het ander niet breken.
      ctx.waitUntil((async () => {
        try { await bewaakRondes(env, ctx, controller.scheduledTime); } catch (e) { console.error(e); }
        try { await bewaakAlarm(env, ctx, controller.scheduledTime); } catch (e) { console.error(e); }
      })());
    } else ctx.waitUntil(nachtwerk(metTeller(env), ctx));
  },
};

const SCHRIJFPADEN = {
  '/ingest': (env, ctx, data) => ontvangBron(env, data),
  '/ingest/klaar': (env, ctx, data) => rondAf(env, ctx, data),
  '/ingest/eigen': (env, ctx, data) => ontvangEigen(env, data),
  '/ingest/koppelingen': (env, ctx, data) => ontvangKoppelingen(env, data),
  '/ingest/archief': (env, ctx, data) => meldArchief(env, data),
  '/ingest/kansen': (env, ctx, data) => ontvangKansen(env, data),
  '/ingest/uit': (env, ctx, data) => ontvangUit(env, ctx, data),
  '/ingest/alarm': (env, ctx, data) => ontvangAlarm(env, ctx, data),
};

/** Haalt een leesantwoord op via de gecachete ingang, of rechtstreeks als die er niet is. */
async function lees(env, ctx, pad, url) {
  const schoon = new URL(`https://journalytics.intern${pad}`);
  for (const naam of LEESPADEN[pad]) {
    const waarde = url.searchParams.get(naam);
    if (waarde !== null && waarde !== '') schoon.searchParams.set(naam, waarde.slice(0, 600));
  }
  try {
    if (ctx.exports && ctx.exports.Data) {
      return await ctx.exports.Data.fetch(new Request(schoon, { method: 'GET' }));
    }
  } catch (e) {
    console.error('Gecachete ingang gaf een fout, rechtstreeks lezen:', e);
  }
  return leesAntwoord(env, schoon);
}

async function leegCache(ctx) {
  try {
    if (ctx.exports && ctx.exports.Data) return await ctx.exports.Data.leegCache();
  } catch (e) {
    console.error('Cache legen mislukt:', e);
  }
  return false;
}

async function leesAntwoord(env, url) {
  try {
    switch (url.pathname) {
      case '/api/nu': return await nu(env, url);
      case '/api/missen': return await missen(env, url);
      case '/api/kansen': return await kansen(env, url);
      case '/api/patronen': return await patronen(env, url);
      case '/api/status': return json(await status(env), 200, CACHE_KOPPEN);
      case '/api/regios': return json(await regios(env), 200, CACHE_KOPPEN);
      case '/api/sites': return json(await sites(env), 200, CACHE_KOPPEN);
      case '/api/posities': return await posities(env, url);
      case '/api/verloop': return await verloop(env, url);
      case '/api/gepubliceerd': return await gepubliceerd(env, url);
      case '/api/artikelen': return await artikelen(env, url);
      default: return leesFout(404, 'Dit pad bestaat niet.');
    }
  } catch (e) {
    console.error(e);
    return leesFout(500, `Er ging iets mis: ${e.message}`);
  }
}

/* ───────────────────────── hulpjes ───────────────────────── */

// Deze dienst hoort niet in een zoekmachine of in de verzameling van een AI-crawler. Elk antwoord
// zegt dat, en /robots.txt vraagt crawlers om helemaal weg te blijven. Het is een verzoek, geen
// slot: de gegevens zelf zitten achter de inlog.
const ROBOTS_KOP = { 'X-Robots-Tag': 'noindex, nofollow, noarchive, nosnippet, noai, noimageai' };
const ROBOTS_TXT = 'User-agent: *\nDisallow: /\n';

function json(data, statuscode = 200, koppen = {}) {
  return new Response(JSON.stringify(data), {
    status: statuscode,
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...ROBOTS_KOP, ...koppen },
  });
}

function leesFout(statuscode, melding) {
  return json({ fout: melding }, statuscode, { 'Cache-Control': 'no-store' });
}

function antwoord(data, statuscode = 200, extraKoppen = {}) {
  const koppen = { ...CORS_KOPPEN, 'Cache-Control': 'no-store', ...extraKoppen };
  if (data === null) return new Response(null, { status: statuscode, headers: { ...ROBOTS_KOP, ...koppen } });
  return json(data, statuscode, koppen);
}

function fout(statuscode, melding) {
  return antwoord({ fout: melding }, statuscode);
}

async function leesJson(request) {
  try {
    const data = await request.json();
    return data && typeof data === 'object' ? data : null;
  } catch {
    return null;
  }
}

function hex(buffer) {
  return [...new Uint8Array(buffer)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

async function sha256(tekst) {
  return hex(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(tekst)));
}

async function hmac(sleutel, bericht) {
  const enc = new TextEncoder();
  const k = await crypto.subtle.importKey('raw', enc.encode(sleutel),
    { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return hex(await crypto.subtle.sign('HMAC', k, enc.encode(bericht)));
}

/** Vergelijkt twee teksten zonder dat de benodigde tijd iets verraadt. */
async function gelijk(a, b) {
  const [ha, hb] = await Promise.all([sha256(String(a)), sha256(String(b))]);
  let verschil = 0;
  for (let i = 0; i < ha.length; i++) verschil |= ha.charCodeAt(i) ^ hb.charCodeAt(i);
  return verschil === 0;
}

function bearer(request) {
  const kop = request.headers.get('Authorization') || '';
  return kop.startsWith('Bearer ') ? kop.slice(7).trim() : '';
}

function tekst(waarde, max) {
  if (waarde === null || waarde === undefined) return null;
  const s = String(waarde).trim();
  return s ? s.slice(0, max) : null;
}

function isoZonderMillis(datum) {
  return datum.toISOString().slice(0, 19) + 'Z';
}

function dagenGeleden(dagen) {
  return isoZonderMillis(new Date(Date.now() - dagen * 86400000));
}

function urenGeleden(uren) {
  return isoZonderMillis(new Date(Date.now() - uren * 3600000));
}

function bewaarDagen(env) {
  const n = parseInt(env.BEWAAR_DAGEN, 10);
  return Number.isFinite(n) && n >= 1 ? n : 30;
}

async function zetMeta(env, sleutel, waarde) {
  tel(env, await env.DB.prepare(
    'INSERT INTO meta (sleutel, waarde) VALUES (?1, ?2) ' +
    'ON CONFLICT(sleutel) DO UPDATE SET waarde = excluded.waarde',
  ).bind(sleutel, JSON.stringify(waarde)).run());
}

/* ───────────────────────── geschreven rijen tellen ─────────────────────────
 *
 * Cloudflare rekent bij D1 in geschreven rijen: elke INSERT, UPDATE en DELETE telt, en een index
 * op een geschreven kolom telt als een extra rij. Gratis zijn er 100.000 per dag; de dag loopt van
 * 00:00 tot 00:00 UTC. Is de grens bereikt, dan weigert D1 de rest van die dag alle opdrachten,
 * ook het lezen: de site is dan leeg tot 01:00 (in de zomer 02:00) Nederlandse tijd.
 * (developers.cloudflare.com/d1/platform/pricing, nagelezen op 23 december 2026.)
 *
 * D1 meldt bij elke opdracht hoeveel rijen hij schreef (meta.rows_written). Dat tellen we hier op:
 * per verzoek in een teller, per ronde door de scraper, per dag in de tabel meta. Zelf bijhouden
 * kost bijna niets: één keer schrijven per ronde. Niet meegeteld is wat de bewaker elke tien
 * minuten en de gebruiksmeting schrijven (samen enkele honderden rijen per dag) en een ronde die
 * halverwege afbreekt. Het getal van Cloudflare zelf staat in het dashboard bij de database,
 * onder Metrics.
 */
const D1_GRATIS_RIJEN_PER_DAG = 100000;
const GESCHREVEN_KOP = 'X-Geschreven';
const GESCHREVEN_DAGEN = 10;

/** Dezelfde omgeving met een eigen teller voor dit verzoek. */
function metTeller(env) {
  return Object.create(env, { teller: { value: { n: 0 } } });
}

/** Telt wat D1 bij deze uitkomsten als geschreven meldt bij de teller van het verzoek op. */
function tel(env, ...uitkomsten) {
  let n = 0;
  for (const u of uitkomsten.flat()) n += Number(u?.meta?.rows_written) || 0;
  if (env.teller) env.teller.n += n;
  return n;
}

const utcDag = (moment = new Date()) => new Date(moment).toISOString().slice(0, 10);

/** Zet rijen bij de telling van vandaag (UTC), onder 'rondes' of 'opschonen'. */
async function telDag(env, soort, rijen) {
  const vorig = await leesMeta(env, 'geschreven');
  const dagen = vorig?.dagen ?? {};
  // Sinds wanneer er geteld wordt: de eerste dag is dus niet compleet
  const sinds = typeof vorig?.sinds === 'string' ? vorig.sinds : isoZonderMillis(new Date());
  const dag = utcDag();
  const vandaag = dagen[dag] ?? {};
  vandaag[soort] = (Number(vandaag[soort]) || 0) + Math.max(0, Math.round(Number(rijen) || 0));
  if (soort === 'rondes') vandaag.aantal_rondes = (Number(vandaag.aantal_rondes) || 0) + 1;
  dagen[dag] = vandaag;
  const bewaard = Object.fromEntries(Object.entries(dagen).sort().slice(-GESCHREVEN_DAGEN));
  await zetMeta(env, 'geschreven', { sinds, dagen: bewaard });
  return bewaard;
}

/** De telling voor het statusscherm en het alarm: vandaag en de dagen ervoor, tegen de grens. */
function geschrevenSamenvatting(meta, moment = Date.now()) {
  const dagen = meta?.dagen && typeof meta.dagen === 'object' ? meta.dagen : {};
  const rij = (dag) => {
    const d = dagen[dag] ?? {};
    const rondes = Number(d.rondes) || 0;
    const opschonen = Number(d.opschonen) || 0;
    return { dag, rondes, opschonen, totaal: rondes + opschonen, aantal_rondes: Number(d.aantal_rondes) || 0 };
  };
  const vandaag = rij(utcDag(moment));
  return {
    grens: D1_GRATIS_RIJEN_PER_DAG,
    sinds: typeof meta?.sinds === 'string' ? meta.sinds : null,
    vandaag: { ...vandaag, procent: Math.round((vandaag.totaal / D1_GRATIS_RIJEN_PER_DAG) * 1000) / 10 },
    dagen: Object.keys(dagen).sort().map(rij),
  };
}

async function leesMeta(env, sleutel) {
  const rij = await env.DB.prepare('SELECT waarde FROM meta WHERE sleutel = ?1').bind(sleutel).first();
  if (!rij) return null;
  try { return JSON.parse(rij.waarde); } catch { return rij.waarde; }
}

/* ───────────────────────── wachtwoorden en inlog ───────────────────────── */

async function controleerScraper(request, env) {
  if (!env.INGEST_TOKEN) {
    return fout(503, 'INGEST_TOKEN is niet ingesteld. Draai de workflow "Worker uitrollen".');
  }
  return (await gelijk(bearer(request), env.INGEST_TOKEN)) ? null : fout(401, 'Onjuist wachtwoord.');
}

function sessieSleutel(env) {
  // Verandert het wachtwoord, dan vervallen alle bestaande inlogs vanzelf.
  return `journalytics-sessie:${env.KIJK_WACHTWOORD}:${env.INGEST_TOKEN || ''}`;
}

async function maakSessie(env) {
  const verloopt = Math.floor(Date.now() / 1000) + SESSIE_DAGEN * 86400;
  const basis = `v1.${verloopt}`;
  return { token: `${basis}.${await hmac(sessieSleutel(env), basis)}`, verloopt };
}

async function controleerSessie(request, env) {
  if (!env.KIJK_WACHTWOORD) {
    return fout(503, 'Er is nog geen wachtwoord ingesteld voor Journalytics.');
  }
  const delen = bearer(request).split('.');
  if (delen.length === 3 && delen[0] === 'v1' && /^\d{9,11}$/.test(delen[1])) {
    const verloopt = Number(delen[1]);
    if (verloopt > Date.now() / 1000) {
      const verwacht = await hmac(sessieSleutel(env), `v1.${delen[1]}`);
      if (await gelijk(delen[2], verwacht)) return null;
    }
  }
  return fout(401, 'Log in om Journalytics te bekijken.');
}

async function login(request, env) {
  if (!env.KIJK_WACHTWOORD) {
    return fout(503, 'Er is nog geen wachtwoord ingesteld voor Journalytics.');
  }
  const adres = request.headers.get('CF-Connecting-IP') || 'onbekend';
  const wie = (await sha256(`${adres}:${env.INGEST_TOKEN || ''}`)).slice(0, 24);
  const venster = Math.floor(Date.now() / 600000);

  const eerder = await env.DB.prepare(
    'SELECT n FROM inlogpogingen WHERE wie = ?1 AND venster = ?2',
  ).bind(wie, venster).first();
  if (eerder && eerder.n >= MAX_INLOGPOGINGEN) {
    return fout(429, 'Te veel pogingen. Probeer het over tien minuten opnieuw.');
  }

  const data = await leesJson(request);
  const gegeven = typeof data?.wachtwoord === 'string' ? data.wachtwoord : '';
  if (!gegeven || !(await gelijk(gegeven, env.KIJK_WACHTWOORD))) {
    await env.DB.prepare(
      `INSERT INTO inlogpogingen (wie, venster, n) VALUES (?1, ?2, 1)
       ON CONFLICT(wie, venster) DO UPDATE SET n = n + 1`,
    ).bind(wie, venster).run();
    return fout(401, 'Dat wachtwoord klopt niet.');
  }
  const { token, verloopt } = await maakSessie(env);
  return antwoord({ token, geldig_tot: isoZonderMillis(new Date(verloopt * 1000)) });
}

/* ───────────────────────── gebruik van de site ─────────────────────────
   De site meldt één keer per dag dat dit apparaat hem geopend heeft. Het apparaat is een
   willekeurig nummer uit de browser; hier wordt het gezouten en versleuteld, zodat de database
   het niet aan een browser kan koppelen. Daarmee is te tellen hoeveel apparaten de site per dag,
   week en maand gebruiken, en niets meer dan dat. */

function nederlandseDag(moment = new Date()) {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Amsterdam' }).format(moment);
}

function dagTerug(dagen) {
  return nederlandseDag(new Date(Date.now() - dagen * 86400000));
}

async function meldGebruik(request, env) {
  const data = await leesJson(request);
  const apparaat = typeof data?.apparaat === 'string' ? data.apparaat : '';
  if (!/^[A-Za-z0-9-]{16,64}$/.test(apparaat)) return fout(400, 'Onbekend apparaat.');
  const regio = REGIOS.has(data?.regio) ? data.regio : 'onbekend';
  const sleutel = (await sha256(`${apparaat}:${env.INGEST_TOKEN || ''}`)).slice(0, 24);
  await env.DB.prepare(
    `INSERT INTO gebruik (dag, apparaat, regio, tv) VALUES (?1, ?2, ?3, ?4)
     ON CONFLICT(dag, apparaat) DO NOTHING`,
  ).bind(nederlandseDag(), sleutel, regio, data?.tv ? 1 : 0).run();
  return antwoord(null, 204);
}

/* ───────────────────────── schrijven ───────────────────────── */

async function ontvangBron(env, data) {
  const ronde = data.ronde;
  if (typeof ronde !== 'string' || !RONDE_PATROON.test(ronde)) {
    return fout(400, 'ronde ontbreekt of heeft niet de vorm 2026-12-09T14:17:00Z.');
  }
  const site = data.site || {};
  const siteId = tekst(site.site_id, 80);
  const regio = tekst(site.regio, 20);
  if (!siteId || !/^[a-z0-9_]+$/.test(siteId)) return fout(400, 'site.site_id ontbreekt.');
  if (!REGIOS.has(regio)) return fout(400, `site.regio moet ${REGIO_NAMEN} zijn.`);

  const succes = data.succes === true;
  const rijen = [];
  const gezien = new Set();
  for (const a of Array.isArray(data.artikelen) ? data.artikelen.slice(0, 50) : []) {
    const url = tekst(a?.url, 1000);
    const titel = tekst(a?.titel, 500);
    const positie = Number.parseInt(a?.positie, 10);
    if (!url || !titel || !Number.isFinite(positie) || positie < 1 || positie > 100) continue;
    const uitgever = tekst(a.uitgever, 80) || siteId;
    const publisherId = tekst(a.publisher_id, 200);
    const sleutel = publisherId ? `${uitgever}|${publisherId}` : url;
    if (gezien.has(sleutel) || gezien.has(`p${positie}`)) continue;
    gezien.add(sleutel);
    gezien.add(`p${positie}`);
    rijen.push({
      sleutel, url, titel, positie, uitgever,
      publisher_id: publisherId,
      premium: a.premium ? 1 : 0,
      publicatie_tijd: tekst(a.publicatie_tijd, 40),
      sectie: tekst(a.sectie, 80),
    });
  }

  const gelukt = succes && rijen.length > 0;
  const foutmelding = gelukt ? null : (tekst(data.foutmelding, 1000) || 'Niets gevonden');
  const duur = Number.isFinite(Number(data.duur_seconden)) ? Number(data.duur_seconden) : null;
  const lijst = JSON.stringify(rijen);
  const db = env.DB;

  const opdrachten = [
    db.prepare(
      `INSERT INTO sites (site_id, naam, regio, soort, ritme, volgorde, scrape_url,
                          laatste_poging, laatste_tijdstip, laatste_aantal, laatste_fout)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11)
       ON CONFLICT(site_id) DO UPDATE SET
         naam = excluded.naam, regio = excluded.regio, soort = excluded.soort,
         ritme = excluded.ritme, volgorde = excluded.volgorde, scrape_url = excluded.scrape_url,
         laatste_poging = MAX(excluded.laatste_poging, COALESCE(sites.laatste_poging, '')),
         laatste_tijdstip = CASE
           WHEN excluded.laatste_tijdstip >= COALESCE(sites.laatste_tijdstip, '')
           THEN excluded.laatste_tijdstip ELSE sites.laatste_tijdstip END,
         laatste_aantal = CASE
           WHEN excluded.laatste_tijdstip >= COALESCE(sites.laatste_tijdstip, '')
           THEN excluded.laatste_aantal ELSE sites.laatste_aantal END,
         laatste_fout = CASE
           WHEN excluded.laatste_poging >= COALESCE(sites.laatste_poging, '')
           THEN excluded.laatste_fout ELSE sites.laatste_fout END`,
    ).bind(
      siteId, tekst(site.naam, 120) || siteId, regio, tekst(site.soort, 20) || 'lokaal',
      tekst(site.ritme, 10) || '6u', Number.parseInt(site.volgorde, 10) || 999,
      tekst(site.scrape_url, 1000), ronde,
      gelukt ? ronde : null, gelukt ? rijen.length : null, foutmelding,
    ),
    db.prepare(
      `INSERT INTO scrape_log (ronde, site_id, succes, aantal, duur_seconden, foutmelding)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6)`,
    ).bind(ronde, siteId, gelukt ? 1 : 0, gelukt ? rijen.length : 0, duur, foutmelding),
  ];

  if (gelukt) {
    opdrachten.push(
      db.prepare(
        `INSERT INTO artikelen (sleutel, url, titel, site_id, uitgever, publisher_id, premium,
                                publicatie_tijd, sectie, eerste_gezien, laatste_gezien)
         SELECT json_extract(j.value, '$.sleutel'), json_extract(j.value, '$.url'),
                json_extract(j.value, '$.titel'), ?2, json_extract(j.value, '$.uitgever'),
                json_extract(j.value, '$.publisher_id'), json_extract(j.value, '$.premium'),
                json_extract(j.value, '$.publicatie_tijd'), json_extract(j.value, '$.sectie'),
                ?3, ?3
         FROM json_each(?1) AS j
         WHERE true
         ON CONFLICT(sleutel) DO UPDATE SET
           url = excluded.url, titel = excluded.titel, premium = excluded.premium,
           publicatie_tijd = COALESCE(excluded.publicatie_tijd, artikelen.publicatie_tijd),
           sectie = COALESCE(excluded.sectie, artikelen.sectie),
           laatste_gezien = MAX(excluded.laatste_gezien, artikelen.laatste_gezien),
           aantal_keren_gezien = artikelen.aantal_keren_gezien + 1`,
      ).bind(lijst, siteId, ronde),
      db.prepare(
        `INSERT OR IGNORE INTO posities (site_id, tijdstip, positie, artikel_id)
         SELECT ?2, ?3, json_extract(j.value, '$.positie'), a.id
         FROM json_each(?1) AS j
         JOIN artikelen a ON a.sleutel = json_extract(j.value, '$.sleutel')`,
      ).bind(lijst, siteId, ronde),
    );
  }

  // Net binnen: wat de uitgever op dezelfde pagina als nieuw toont. Elk verhaal komt per regio
  // één keer in de tabel, met het moment waarop het voor het eerst gezien is. Een verhaal dat er
  // al staat kost geen schrijfactie. Dit staat los van de lijst: ook een pagina zonder
  // "Meest gelezen" heeft dit blok.
  const nieuw = [];
  const nieuwGezien = new Set();
  for (const v of Array.isArray(data.net_binnen) ? data.net_binnen.slice(0, 20) : []) {
    const url = tekst(v?.url, 1000);
    const titel = tekst(v?.titel, 500);
    if (!url || !titel || !/^https?:\/\//i.test(url)) continue;
    const uitgever = tekst(v.uitgever, 80) || siteId;
    const publisherId = tekst(v.publisher_id, 200);
    const sleutel = publisherId ? `${uitgever}|${publisherId}` : url;
    if (nieuwGezien.has(sleutel)) continue;
    nieuwGezien.add(sleutel);
    const tijd = tekst(v.publicatie_tijd, 40);
    const dag = tekst(v.publicatie_dag, 12);
    nieuw.push({
      sleutel, url, titel,
      premium: v.premium ? 1 : 0,
      sectie: tekst(v.sectie, 80),
      publicatie_tijd: tijd && RONDE_PATROON.test(tijd) ? tijd : null,
      publicatie_dag: dag && /^\d{4}-\d{2}-\d{2}$/.test(dag) ? dag : null,
    });
  }
  if (nieuw.length > 0) {
    opdrachten.push(db.prepare(
      `INSERT OR IGNORE INTO gepubliceerd (regio, sleutel, site_id, url, titel, premium, sectie,
                                           publicatie_tijd, publicatie_dag, eerste_gezien)
       SELECT ?2, json_extract(j.value, '$.sleutel'), ?3, json_extract(j.value, '$.url'),
              json_extract(j.value, '$.titel'), json_extract(j.value, '$.premium'),
              json_extract(j.value, '$.sectie'), json_extract(j.value, '$.publicatie_tijd'),
              json_extract(j.value, '$.publicatie_dag'), ?4
       FROM json_each(?1) AS j`,
    ).bind(JSON.stringify(nieuw), regio, siteId, ronde));
  }

  const uitkomsten = await db.batch(opdrachten);
  tel(env, uitkomsten);
  const grootte = uitkomsten.at(-1)?.meta?.size_after ?? null;
  return antwoord({ ok: true, site_id: siteId, opgeslagen: gelukt ? rijen.length : 0,
    net_binnen: nieuw.length, database_bytes: grootte });
}

async function rondAf(env, ctx, data) {
  const ronde = data.ronde;
  if (typeof ronde !== 'string' || !RONDE_PATROON.test(ronde)) {
    return fout(400, 'ronde ontbreekt of heeft niet de vorm 2026-12-09T14:17:00Z.');
  }
  const getal = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
  const uitkomst = await env.DB.prepare(
    `INSERT INTO rondes (ronde, klaar_om, bronnen_gelukt, bronnen_mislukt,
                         bronnen_overgeslagen, artikelen, duur_seconden)
     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)
     ON CONFLICT(ronde) DO UPDATE SET
       klaar_om = excluded.klaar_om, bronnen_gelukt = excluded.bronnen_gelukt,
       bronnen_mislukt = excluded.bronnen_mislukt,
       bronnen_overgeslagen = excluded.bronnen_overgeslagen,
       artikelen = excluded.artikelen, duur_seconden = excluded.duur_seconden`,
  ).bind(
    ronde, isoZonderMillis(new Date()), getal(data.bronnen_gelukt), getal(data.bronnen_mislukt),
    getal(data.bronnen_overgeslagen), getal(data.artikelen), getal(data.duur_seconden),
  ).run();
  tel(env, uitkomst);

  await zetMeta(env, 'database_bytes', uitkomst.meta?.size_after ?? null);
  // Wat deze ronde schreef: wat de scraper optelde uit de antwoorden, plus dit afronden zelf
  // (en twee rijen voor het bijschrijven van de telling)
  const geschreven = Math.round(getal(data.rijen_geschreven)) + (env.teller?.n ?? 0) + 2;
  try {
    await telDag(env, 'rondes', geschreven);
  } catch (e) {
    console.error('Telling van de geschreven rijen mislukt:', e);     // de ronde zelf is wel af
  }
  const cacheGeleegd = await leegCache(ctx);
  return antwoord({ ok: true, ronde, cache_geleegd: cacheGeleegd, rijen_geschreven: geschreven });
}

/* ───────────────────────── wat wij missen: eigen artikelen en koppelingen ───────────────────────── */

/** Alle artikelen die de scraper op een eigen site zag staan (niet alleen de meest gelezen). */
async function ontvangEigen(env, data) {
  const ronde = data.ronde;
  if (typeof ronde !== 'string' || !RONDE_PATROON.test(ronde)) {
    return fout(400, 'ronde ontbreekt of heeft niet de vorm 2026-12-09T14:17:00Z.');
  }
  const siteId = tekst(data.site_id, 80);
  const regio = tekst(data.regio, 20);
  if (!siteId || !/^[a-z0-9_]+$/.test(siteId)) return fout(400, 'site_id ontbreekt.');
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);

  const rijen = [];
  const gezien = new Set();
  for (const a of Array.isArray(data.artikelen) ? data.artikelen.slice(0, 400) : []) {
    const url = tekst(a?.url, 1000);
    const titel = tekst(a?.titel, 500);
    if (!url || !titel || !/^https?:\/\//i.test(url)) continue;
    const sleutel = `${siteId}|${tekst(a.publisher_id, 200) || url}`;
    if (gezien.has(sleutel)) continue;
    gezien.add(sleutel);
    const publicatie = tekst(a.publicatie_tijd, 40);
    rijen.push({
      sleutel, url, titel, sectie: tekst(a.sectie, 80),
      publicatie_tijd: publicatie && RONDE_PATROON.test(publicatie) ? publicatie : null,
    });
  }
  if (rijen.length === 0) return antwoord({ ok: true, site_id: siteId, opgeslagen: 0 });

  tel(env, await env.DB.prepare(
    `INSERT INTO eigen_artikelen (sleutel, site_id, regio, url, titel, sectie, publicatie_tijd,
                                  eerste_gezien, laatste_gezien)
     SELECT json_extract(j.value, '$.sleutel'), ?2, ?3, json_extract(j.value, '$.url'),
            json_extract(j.value, '$.titel'), json_extract(j.value, '$.sectie'),
            json_extract(j.value, '$.publicatie_tijd'), ?4, ?4
     FROM json_each(?1) AS j
     WHERE true
     ON CONFLICT(sleutel) DO UPDATE SET
       url = excluded.url, titel = excluded.titel,
       sectie = COALESCE(excluded.sectie, eigen_artikelen.sectie),
       publicatie_tijd = COALESCE(excluded.publicatie_tijd, eigen_artikelen.publicatie_tijd),
       laatste_gezien = MAX(excluded.laatste_gezien, eigen_artikelen.laatste_gezien)`,
  ).bind(JSON.stringify(rijen), siteId, regio, ronde).run());
  return antwoord({ ok: true, site_id: siteId, opgeslagen: rijen.length });
}

/** Wat de koppelaar nodig heeft: recente verhalen van concurrenten en onze eigen artikelen. */
async function koppelstof(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const db = env.DB;
  const [concurrent, eigen] = await db.batch([
    db.prepare(
      `SELECT a.id, a.titel, a.url, a.sectie, a.eerste_gezien,
              k.eigen_id AS vorige_eigen_id, k.oordeel AS vorig_oordeel, k.score AS vorige_score
       FROM artikelen a
       LEFT JOIN oordelen k ON k.artikel_id = a.id AND k.regio = ?1
       WHERE a.id IN (
         SELECT DISTINCT p.artikel_id FROM posities p JOIN sites s ON s.site_id = p.site_id
         WHERE s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT} AND p.tijdstip >= ?2)
       LIMIT 3000`,
    ).bind(regio, urenGeleden(KOPPEL_UREN)),
    db.prepare(
      `SELECT id, titel, url, sectie, publicatie_tijd, eerste_gezien
       FROM eigen_artikelen WHERE regio = ?1 AND laatste_gezien >= ?2
       ORDER BY laatste_gezien DESC LIMIT 6000`,
    ).bind(regio, dagenGeleden(EIGEN_DAGEN)),
  ]);
  return antwoord({ regio, concurrent: concurrent.results, eigen: eigen.results });
}

async function ontvangKoppelingen(env, data) {
  const regio = tekst(data.regio, 20);
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const rijen = [];
  for (const k of Array.isArray(data.koppelingen) ? data.koppelingen.slice(0, 3000) : []) {
    const artikelId = Number.parseInt(k?.artikel_id, 10);
    if (!Number.isInteger(artikelId) || artikelId < 1 || !OORDELEN.has(k.oordeel)) continue;
    const eigenId = Number.parseInt(k.eigen_id, 10);
    const score = Number(k.score);
    rijen.push({
      artikel_id: artikelId,
      eigen_id: Number.isInteger(eigenId) && eigenId > 0 ? eigenId : null,
      score: Number.isFinite(score) ? Math.max(0, Math.min(1, score)) : 0,
      oordeel: k.oordeel,
    });
  }
  const nu = isoZonderMillis(new Date());
  if (rijen.length > 0) {
    tel(env, await env.DB.prepare(
      `INSERT INTO oordelen (artikel_id, regio, eigen_id, score, oordeel, bijgewerkt)
       SELECT json_extract(j.value, '$.artikel_id'), ?3, json_extract(j.value, '$.eigen_id'),
              json_extract(j.value, '$.score'), json_extract(j.value, '$.oordeel'), ?2
       FROM json_each(?1) AS j
       WHERE true
       ON CONFLICT(artikel_id, regio) DO UPDATE SET
         eigen_id = excluded.eigen_id, score = excluded.score, oordeel = excluded.oordeel,
         bijgewerkt = excluded.bijgewerkt`,
    ).bind(JSON.stringify(rijen), nu, regio).run());
  }
  await zetMeta(env, `gekoppeld_${regio}`, nu);
  return antwoord({ ok: true, opgeslagen: rijen.length });
}

/* ───────────────────────── de kansenlijst ───────────────────────── */

/**
 * De kansenlijst is de korte lijst voor de redactie: verhalen van concurrenten die nu het zwaarst
 * in de lijsten staan en die wij (nog) niet hebben. Het rekenwerk (bundelen van hetzelfde nieuws
 * bij verschillende titels, punten per verhaal) doet de scraper in kansen.py; de Worker levert
 * de grondstof en bewaart de uitkomst per regio.
 */
async function kansstof(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const db = env.DB;
  const [bronnen, rijen] = await db.batch([
    db.prepare(
      `SELECT site_id, naam, soort, laatste_tijdstip, laatste_poging, laatste_fout
       FROM sites WHERE regio = ?1 AND soort NOT IN ${GEEN_CONCURRENT}`,
    ).bind(regio),
    // Alleen wat er bij de laatste geslaagde meting van elke bron in de lijst stond
    db.prepare(
      `SELECT p.site_id, p.positie, a.id AS artikel_id, a.titel, a.url, a.premium, a.sectie,
              a.uitgever, a.eerste_gezien, k.oordeel, k.score,
              e.titel AS eigen_titel, e.url AS eigen_url
       FROM sites s
       JOIN posities p ON p.site_id = s.site_id AND p.tijdstip = s.laatste_tijdstip
       JOIN artikelen a ON a.id = p.artikel_id
       LEFT JOIN oordelen k ON k.artikel_id = a.id AND k.regio = ?1
       LEFT JOIN eigen_artikelen e ON e.id = k.eigen_id
       WHERE s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT}
       LIMIT 2000`,
    ).bind(regio),
  ]);
  return antwoord({ regio, bronnen: bronnen.results, rijen: rijen.results });
}

const alleenWeb = (waarde) => {
  const adres = tekst(waarde, 600);
  return adres && /^https?:\/\//i.test(adres) ? adres : null;
};

/** Bewaart de kansenlijst van één regio. Alles wordt nagelopen: het komt van buiten. */
async function ontvangKansen(env, data) {
  const regio = tekst(data.regio, 20);
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const getal = (waarde, max) => {
    const n = Number(waarde);
    return Number.isFinite(n) ? Math.max(0, Math.min(max, n)) : 0;
  };
  const lijst = [];
  for (const k of Array.isArray(data.kansen) ? data.kansen.slice(0, 40) : []) {
    const titel = tekst(k?.titel, 300);
    const url = alleenWeb(k?.url);
    if (!titel || !url) continue;
    lijst.push({
      punten: Math.round(getal(k.punten, 100000) * 10) / 10,
      titel,
      url,
      premium: Boolean(k.premium),
      bron: tekst(k.bron, 120),
      oordeel: k.oordeel === 'twijfel' ? 'twijfel' : 'gemist',
      eigen: k.eigen && tekst(k.eigen.titel, 300) && alleenWeb(k.eigen.url)
        ? { titel: tekst(k.eigen.titel, 300), url: alleenWeb(k.eigen.url) } : null,
      sinds: RONDE_PATROON.test(k.sinds || '') ? k.sinds : null,
      titels: Math.round(getal(k.titels, 500)),
      ids: (Array.isArray(k.ids) ? k.ids : []).slice(0, 20)
        .map((id) => Number.parseInt(id, 10)).filter((id) => Number.isInteger(id) && id > 0),
      lijsten: (Array.isArray(k.lijsten) ? k.lijsten : []).slice(0, 12).map((l) => ({
        site_id: tekst(l?.site_id, 80), naam: tekst(l?.naam, 120), plek: Math.round(getal(l?.plek, 100)),
      })).filter((l) => l.naam && l.plek > 0),
      ook: (Array.isArray(k.ook) ? k.ook : []).slice(0, 6).map((o) => ({
        titel: tekst(o?.titel, 300), url: alleenWeb(o?.url), bron: tekst(o?.bron, 120),
      })).filter((o) => o.titel && o.url),
    });
  }
  await zetMeta(env, `kansen_${regio}`, {
    berekend: isoZonderMillis(new Date()),
    verhalen: Math.round(getal(data.verhalen, 100000)),
    kansen: lijst,
  });
  return antwoord({ ok: true, bewaard: lijst.length });
}

async function kansen(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return leesFout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const bewaard = await leesMeta(env, `kansen_${regio}`);
  return json({ regio, berekend: null, verhalen: 0, kansen: [], ...(bewaard ?? {}) }, 200, CACHE_KOPPEN);
}

/* ───────────────────────── rondes starten ───────────────────────── */

/**
 * De bewaker. GitHub slaat geplande runs geregeld over (in december 2026 negen van de tien), dus
 * de klok van Cloudflare start de rondes: elke tien minuten kijkt de Worker of het tijd is, en
 * zo ja start hij de workflow Scrapen via de GitHub-API. Wanneer het tijd is staat in klok.js:
 * op elk even uur, Nederlandse tijd, van 06:00 tot en met 00:00. Tussen de ronde van middernacht
 * en 06:00 start er niets (de nachtpauze, sinds 22 december 2026). Dat zijn tien rondes per dag.
 * Draait er toch een ronde uit GitHubs eigen schema of een handmatige, dan telt die gewoon mee.
 *
 * Nodig: het secret START_TOKEN (een GitHub-sleutel die alleen in deze repo Actions mag starten)
 * en de variabele START_REPO; uitrollen.yml zet beide. Zonder sleutel doet de bewaker niets.
 */
const BEWAKER_CRON = '*/10 * * * *';

async function bewaakRondes(env, ctx, moment) {
  if (!env.START_TOKEN || !env.START_REPO) return;
  // Het moment waarvoor de klok afging; zo is de bewaker ook voor een ander tijdstip te testen
  const nu = Number.isFinite(moment) && moment > 0 ? moment : Date.now();
  const [laatste, start] = await Promise.all([
    env.DB.prepare('SELECT ronde FROM scrape_log ORDER BY id DESC LIMIT 1').first(),
    leesMeta(env, 'start'),
  ]);
  const minutenSinds = (tekst) => (tekst ? (nu - Date.parse(tekst)) / 60000 : Infinity);
  const laatsteRonde = laatste?.ronde ? Date.parse(laatste.ronde) : null;
  if (!magStarten(nu, laatsteRonde, start?.gelukt === false)) return;
  // Na een startpoging eerst afwachten of de ronde binnenkomt, ook als het starten mislukte
  const wacht = Number(env.START_WACHT_MINUTEN) || 25;
  if (minutenSinds(start?.tijd) < wacht) return;

  let code = 0;
  let melding = null;
  try {
    const r = await fetch(
      `${env.START_API || 'https://api.github.com'}/repos/${env.START_REPO}/actions/workflows/scrapen.yml/dispatches`,
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${env.START_TOKEN}`,
          Accept: 'application/vnd.github+json',
          'X-GitHub-Api-Version': '2022-11-28',
          'User-Agent': 'journalytics-worker',
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ ref: 'main' }),
      },
    );
    code = r.status;
    if (!r.ok) {
      melding = code === 401 ? 'GitHub weigert de sleutel (401). Waarschijnlijk is START_TOKEN verlopen of ingetrokken.'
        : code === 403 || code === 404 ? `GitHub geeft ${code}: mag de sleutel in deze repo Actions starten (Actions: Read and write)?`
          : `GitHub gaf ${code}: ${(await r.text()).slice(0, 200)}`;
    }
  } catch (e) {
    melding = `GitHub is niet bereikbaar (${String(e?.message ?? e).slice(0, 120)})`;
  }
  await zetMeta(env, 'start', {
    tijd: isoZonderMillis(new Date(nu)),
    gelukt: melding === null,
    fout: melding,
    laatst_gelukt: melding === null ? isoZonderMillis(new Date(nu)) : (start?.laatst_gelukt ?? null),
    // Hoe vaak het starten nu achter elkaar is mislukt; het alarm meldt het vanaf de tweede keer
    reeks: melding === null ? 0 : (Number(start?.reeks) || 0) + 1,
  });
  // Het statusscherm wordt uren bewaard en pas ververst als er een ronde binnenkomt. Mislukt het
  // starten, dan komt er geen ronde en zou de melding nooit te zien zijn. Daarom hier verversen.
  if (ctx) await leegCache(ctx);
}

/* ───────────────────────── het alarm ───────────────────────── */

/**
 * Het alarm (alarm.js zegt wat een probleem is). Elke tien minuten kijkt bewaakAlarm wat er open
 * staat en bewaart dat, zodat het statusscherm het toont. Moet er iets gemeld worden, dan start
 * de Worker de workflow bewaking.yml. Die vraagt hier op wat er te melden is (/ingest/alarm) en
 * mislukt met opzet, waarna GitHub de eigenaar van de repo mailt.
 *
 * bewaking.yml loopt ook elk uur op het schema van GitHub zelf. Dat is de tweede weg: weigert
 * GitHub de sleutel waarmee de Worker workflows start, dan komt de melding langs die kant.
 */
const ALARM_START_WACHT_MINUTEN = 30;

async function alarmStand(env, nu) {
  const db = env.DB;
  const [laatste, rondes, groot, meta] = await db.batch([
    db.prepare('SELECT ronde FROM scrape_log ORDER BY id DESC LIMIT 1'),
    db.prepare('SELECT ronde, duur_seconden FROM rondes ORDER BY ronde DESC LIMIT 2'),
    db.prepare("SELECT naam, laatste_poging, laatste_tijdstip FROM sites WHERE ritme = '2u'"),
    db.prepare("SELECT sleutel, waarde FROM meta WHERE sleutel IN ('start', 'archief', 'database_bytes', 'alarm', 'geschreven')"),
  ]);
  const m = {};
  for (const r of meta.results) {
    try { m[r.sleutel] = JSON.parse(r.waarde); } catch { m[r.sleutel] = null; }
  }
  const namen = rondes.results.map((r) => r.ronde);
  const metingen = namen.length ? (await db.prepare(
    `SELECT l.ronde, l.succes, l.foutmelding, COALESCE(s.naam, l.site_id) AS naam, s.scrape_url
     FROM scrape_log l LEFT JOIN sites s ON s.site_id = l.site_id
     WHERE l.ronde IN (?1, ?2)`,
  ).bind(namen[0], namen[1] ?? namen[0]).all()).results : [];
  const bytes = Number(m.database_bytes);
  const stand = {
    laatsteRonde: laatste.results[0]?.ronde ? Date.parse(laatste.results[0].ronde) : null,
    rondes: rondes.results.map((r) => ({ ...r, metingen: metingen.filter((x) => x.ronde === r.ronde) })),
    groot: groot.results,
    start: m.start ?? null,
    startIngesteld: Boolean(env.START_TOKEN && env.START_REPO),
    archief: m.archief ?? null,
    databaseProcent: Number.isFinite(bytes) && bytes > 0 ? (bytes / D1_GRATIS_MAX_BYTES) * 100 : null,
    bewaarDagen: bewaarDagen(env),
    // Geschreven rijen vandaag (UTC) en gisteren, tegen de gratis grens per dag
    rijen: (() => {
      const g = geschrevenSamenvatting(m.geschreven, nu);
      const heel = g.dagen.filter((d) => d.dag < g.vandaag.dag && (!g.sinds || d.dag > g.sinds.slice(0, 10)));
      return { vandaag: g.vandaag.totaal, vorige: heel.at(-1)?.totaal ?? null, grens: g.grens };
    })(),
  };
  const vorig = m.alarm && typeof m.alarm === 'object' ? m.alarm : {};
  return { vorig, ...alarmWerkBij(vorig, alarmProblemen(stand, nu), nu) };
}

async function bewaakAlarm(env, ctx, moment) {
  const nu = Number.isFinite(moment) && moment > 0 ? moment : Date.now();
  const { vorig, open, dicht, melden, veranderd } = await alarmStand(env, nu);
  const bewaar = { ...vorig, open, dicht };
  let schrijven = veranderd;

  // Iets te melden: de workflow starten die de mail veroorzaakt. Niet vaker dan eens per half uur,
  // want de workflow moet eerst de kans krijgen om op te halen wat er te melden is.
  const sindsStart = vorig.start?.tijd ? (nu - Date.parse(vorig.start.tijd)) / 60000 : Infinity;
  if (melden.length && env.START_TOKEN && env.START_REPO && sindsStart >= ALARM_START_WACHT_MINUTEN) {
    let melding = null;
    try {
      const r = await fetch(
        `${env.START_API || 'https://api.github.com'}/repos/${env.START_REPO}/actions/workflows/bewaking.yml/dispatches`,
        {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${env.START_TOKEN}`,
            Accept: 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
            'User-Agent': 'journalytics-worker',
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({ ref: 'main' }),
        },
      );
      if (!r.ok) melding = `GitHub gaf ${r.status}`;
    } catch (e) {
      melding = `GitHub is niet bereikbaar (${plat(e?.message ?? e, 120)})`;
    }
    bewaar.start = { tijd: isoZonderMillis(new Date(nu)), gelukt: melding === null, fout: melding };
    schrijven = true;
  }

  if (schrijven) {
    await zetMeta(env, 'alarm', bewaar);
    // Het statusscherm wordt bewaard tot er een ronde binnenkomt; bij een storing komt die niet
    if (veranderd && ctx) await leegCache(ctx);
  }
}

/**
 * De workflow bewaking.yml vraagt wat er te melden is. Wat hier wordt teruggegeven geldt als
 * gemeld: de workflow mislukt ermee en GitHub stuurt de mail.
 *   { door: 'schedule' | 'workflow_dispatch', proef: true }
 * Met proef komt er een proefmelding terug en verandert er niets.
 */
async function ontvangAlarm(env, ctx, data) {
  // Alleen in de lokale test mag de aanroeper zelf zeggen hoe laat het is
  const nu = env.ALARM_PROEFKLOK === '1' && Number(data.moment) > 0 ? Number(data.moment) : Date.now();
  if (data.proef === true) {
    return antwoord({
      ok: true, proef: true,
      kop: 'Proefmelding: het alarm van Journalytics werkt',
      tekst: 'Dit is een proef. Krijg je hier een e-mail van GitHub over, dan komt een echte melding ook aan. Er is niets aan de hand.',
    });
  }
  const { vorig, open, dicht, melden } = await alarmStand(env, nu);
  const { kop, tekst } = alarmOpmaak(open, melden);
  const tijd = isoZonderMillis(new Date(nu));
  for (const sleutel of melden) open[sleutel].gemeld = tijd;
  await zetMeta(env, 'alarm', {
    ...vorig, open, dicht,
    controle: { tijd, door: plat(data.door, 30) || null },
    ...(melden.length ? { laatste_melding: { tijd, kop } } : {}),
  });
  if (melden.length && ctx) await leegCache(ctx);
  return antwoord({ ok: true, kop, tekst, gemeld: melden, open: Object.keys(open) });
}

/** Voor het statusscherm: wat er open staat en wanneer er voor het laatst is gekeken. */
function alarmSamenvatting(alarm) {
  const a = alarm && typeof alarm === 'object' ? alarm : {};
  return {
    open: Object.entries(a.open ?? {}).map(([sleutel, p]) => ({
      sleutel, kop: p.kop, tekst: p.tekst, sinds: p.sinds ?? null, gemeld: p.gemeld ?? null,
    })),
    controle: a.controle ?? null,
    laatste_melding: a.laatste_melding ?? null,
    start: a.start ?? null,
  };
}

/* ───────────────────────── het archief ───────────────────────── */

/**
 * Wat de scraper nodig heeft om een dag als CSV weg te schrijven.
 *   zonder parameters        vanaf wanneer er metingen zijn
 *   ?van=...&tot=...         welke rondes er in dat tijdvak zijn
 *   ?ronde=...               alle plekken van die ronde, met artikel, bron en oordeel
 *   ?eigen=1&van=...&tot=... de eigen artikelen die in dat tijdvak voor het eerst gezien zijn
 * Een antwoord gaat nooit over meer dan één ronde, zodat het klein blijft.
 */
async function archiefstof(env, url) {
  const db = env.DB;
  const ronde = url.searchParams.get('ronde');
  const van = url.searchParams.get('van');
  const tot = url.searchParams.get('tot');
  const tijdvak = RONDE_PATROON.test(van || '') && RONDE_PATROON.test(tot || '');

  if (ronde) {
    if (!RONDE_PATROON.test(ronde)) return fout(400, 'ronde heeft niet de vorm 2026-12-09T14:17:00Z.');
    const rijen = await db.prepare(
      `SELECT p.tijdstip, s.regio, s.site_id, s.naam AS bron, s.soort, p.positie,
              a.id AS artikel_id, a.titel, a.url, a.premium, a.sectie, a.uitgever,
              a.publicatie_tijd, a.eerste_gezien,
              k.oordeel, k.score, e.url AS eigen_url
       FROM posities p
       JOIN sites s ON s.site_id = p.site_id
       JOIN artikelen a ON a.id = p.artikel_id
       LEFT JOIN oordelen k ON k.artikel_id = a.id AND k.regio = s.regio
       LEFT JOIN eigen_artikelen e ON e.id = k.eigen_id
       WHERE p.tijdstip = ?1
       ORDER BY s.regio, s.volgorde, p.positie
       LIMIT 5000`,
    ).bind(ronde).all();
    return antwoord({ ronde, rijen: rijen.results });
  }

  if (url.searchParams.get('eigen')) {
    if (!tijdvak) return fout(400, 'van en tot ontbreken of hebben niet de vorm 2026-12-09T14:17:00Z.');
    const rijen = await db.prepare(
      `SELECT e.eerste_gezien, e.regio, e.site_id, s.naam AS site, e.titel, e.url, e.sectie,
              e.publicatie_tijd
       FROM eigen_artikelen e LEFT JOIN sites s ON s.site_id = e.site_id
       WHERE e.eerste_gezien >= ?1 AND e.eerste_gezien < ?2
       ORDER BY e.eerste_gezien, e.site_id, e.id
       LIMIT 5000`,
    ).bind(van, tot).all();
    return antwoord({ van, tot, rijen: rijen.results });
  }

  if (tijdvak) {
    const rondes = await db.prepare(
      'SELECT DISTINCT tijdstip FROM posities WHERE tijdstip >= ?1 AND tijdstip < ?2 ORDER BY tijdstip',
    ).bind(van, tot).all();
    return antwoord({ van, tot, rondes: rondes.results.map((r) => r.tijdstip) });
  }

  const oudste = await db.prepare('SELECT MIN(tijdstip) AS t FROM posities').first();
  return antwoord({ oudste: oudste?.t ?? null, bewaar_dagen: bewaarDagen(env) });
}

/** De scraper meldt tot welke dag het archief is bijgewerkt, of wat er misging. */
async function meldArchief(env, data) {
  const dag = tekst(data.laatste_dag, 10);
  await zetMeta(env, 'archief', {
    laatste_dag: dag && /^\d{4}-\d{2}-\d{2}$/.test(dag) ? dag : null,
    repo: tekst(data.repo, 140),
    fout: tekst(data.fout, 500),
    bijgewerkt: isoZonderMillis(new Date()),
  });
  return antwoord({ ok: true });
}

/* ───────────────────────── nachtwerk: opschonen en patronen ───────────────────────── */

async function nachtwerk(env, ctx) {
  const verslag = await schoonOp(env);
  for (const regio of REGIOS) {
    try {
      await berekenPatronen(env, regio);
    } catch (e) {
      console.error(`Patronen voor ${regio} mislukt:`, e);
    }
  }
  // Alles wat deze nacht schreef (het verwijderen, de verslagen en de patronen per regio)
  try {
    await telDag(env, 'opschonen', (env.teller?.n ?? verslag.rijen_geschreven) + 2);
  } catch (e) {
    console.error('Telling van het opschonen mislukt:', e);
  }
  await leegCache(ctx);
  console.log('Nachtwerk klaar:', JSON.stringify(verslag));
  return verslag;
}

async function schoonOp(env) {
  const dagen = bewaarDagen(env);
  const grens = dagenGeleden(dagen);
  const db = env.DB;
  const verwijderen = await db.batch([
    db.prepare('DELETE FROM posities WHERE tijdstip < ?1').bind(grens),
    db.prepare('DELETE FROM artikelen WHERE laatste_gezien < ?1').bind(grens),
    db.prepare('DELETE FROM scrape_log WHERE ronde < ?1').bind(grens),
    db.prepare('DELETE FROM rondes WHERE ronde < ?1').bind(grens),
    db.prepare('DELETE FROM inlogpogingen WHERE venster < ?1')
      .bind(Math.floor(Date.now() / 600000) - 144),
    db.prepare('DELETE FROM eigen_artikelen WHERE laatste_gezien < ?1').bind(grens),
    db.prepare('DELETE FROM gepubliceerd WHERE eerste_gezien < ?1').bind(grens),
    db.prepare('DELETE FROM oordelen WHERE artikel_id NOT IN (SELECT id FROM artikelen)'),
    db.prepare('DELETE FROM gebruik WHERE dag < ?1').bind(dagTerug(GEBRUIK_BEWAAR_DAGEN)),
  ]);
  const [pos, art, log, rondes, , eigen, koppel] = verwijderen;
  // Verwijderen telt bij Cloudflare ook als schrijven, met de indexen erbij
  const geschreven = tel(env, verwijderen);
  const tellingen = await db.batch([
    db.prepare('SELECT COUNT(*) AS n FROM posities'),
    db.prepare('SELECT COUNT(*) AS n FROM artikelen'),
  ]);
  const verslag = {
    op: isoZonderMillis(new Date()),
    bewaar_dagen: dagen,
    grens,
    verwijderd: {
      posities: pos.meta?.changes ?? 0,
      artikelen: art.meta?.changes ?? 0,
      scrape_log: log.meta?.changes ?? 0,
      rondes: rondes.meta?.changes ?? 0,
      eigen_artikelen: eigen.meta?.changes ?? 0,
      koppelingen: koppel.meta?.changes ?? 0,
    },
    over: {
      posities: tellingen[0].results?.[0]?.n ?? null,
      artikelen: tellingen[1].results?.[0]?.n ?? null,
    },
    database_bytes: koppel.meta?.size_after ?? rondes.meta?.size_after ?? null,
    rijen_geschreven: geschreven,
  };
  await zetMeta(env, 'laatste_opschoning', verslag);
  await zetMeta(env, 'database_bytes', verslag.database_bytes);
  return verslag;
}

/**
 * Patronen over de hele bewaartermijn, alleen voor concurrenten (niet de eigen sites).
 * Dit leest veel rijen, daarom gebeurt het één keer per nacht en wordt de uitkomst bewaard.
 */
async function berekenPatronen(env, regio) {
  const vanaf = dagenGeleden(bewaarDagen(env));
  const db = env.DB;
  const [verhalen, rubrieken, bronnen, bereik] = await db.batch([
    db.prepare(
      `WITH per_bron AS (
         SELECT p.artikel_id, p.site_id,
                COUNT(*) * (CASE s.ritme WHEN '2u' THEN 2 WHEN '8u' THEN 8 WHEN '24u' THEN 24 ELSE 6 END) AS uren,
                MIN(p.positie) AS beste, MIN(p.tijdstip) AS eerste, MAX(p.tijdstip) AS laatste
         FROM posities p JOIN sites s ON s.site_id = p.site_id
         WHERE s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT} AND p.tijdstip >= ?2
         GROUP BY p.artikel_id, p.site_id)
       SELECT a.id, a.titel, a.url, a.uitgever, a.sectie, a.premium,
              MAX(b.uren) AS uren, COUNT(*) AS bronnen, MIN(b.beste) AS beste,
              MIN(b.eerste) AS eerste, MAX(b.laatste) AS laatste
       FROM per_bron b JOIN artikelen a ON a.id = b.artikel_id
       GROUP BY a.id ORDER BY uren DESC, bronnen DESC, beste LIMIT 40`,
    ).bind(regio, vanaf),
    db.prepare(
      `SELECT COALESCE(a.sectie, 'onbekend') AS rubriek, s.soort,
              COUNT(*) AS plekken, COUNT(DISTINCT a.id) AS verhalen
       FROM posities p JOIN sites s ON s.site_id = p.site_id
       JOIN artikelen a ON a.id = p.artikel_id
       WHERE s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT} AND p.tijdstip >= ?2
       GROUP BY rubriek, s.soort ORDER BY plekken DESC LIMIT 60`,
    ).bind(regio, vanaf),
    db.prepare(
      `SELECT s.site_id, s.naam, s.soort, s.ritme,
              COUNT(DISTINCT p.tijdstip) AS metingen, COUNT(DISTINCT p.artikel_id) AS verhalen,
              COUNT(*) AS plekken, SUM(a.premium) AS premium_plekken,
              MIN(p.tijdstip) AS eerste, MAX(p.tijdstip) AS laatste
       FROM posities p JOIN sites s ON s.site_id = p.site_id
       JOIN artikelen a ON a.id = p.artikel_id
       WHERE s.regio = ?1 AND p.tijdstip >= ?2
       GROUP BY s.site_id ORDER BY s.volgorde`,
    ).bind(regio, vanaf),
    db.prepare(
      `SELECT MIN(p.tijdstip) AS eerste, MAX(p.tijdstip) AS laatste, COUNT(*) AS plekken
       FROM posities p JOIN sites s ON s.site_id = p.site_id
       WHERE s.regio = ?1 AND p.tijdstip >= ?2`,
    ).bind(regio, vanaf),
  ]);
  const uitkomst = {
    regio,
    berekend_op: isoZonderMillis(new Date()),
    bewaar_dagen: bewaarDagen(env),
    eerste_meting: bereik.results[0]?.eerste ?? null,
    laatste_meting: bereik.results[0]?.laatste ?? null,
    plekken: bereik.results[0]?.plekken ?? 0,
    verhalen: verhalen.results.map((v) => ({ ...v, premium: v.premium === 1 })),
    rubrieken: rubrieken.results,
    bronnen: bronnen.results,
  };
  await zetMeta(env, `patronen_${regio}`, uitkomst);
  return uitkomst;
}

/* ───────────────────────── lezen ───────────────────────── */

async function status(env) {
  const db = env.DB;
  const [rondes, fouten, aantalSites, meta, eigen, perDag, week, maand, perRegio] = await db.batch([
    db.prepare('SELECT * FROM rondes ORDER BY ronde DESC LIMIT 36'),
    db.prepare(
      `SELECT site_id, naam, regio, laatste_poging, laatste_tijdstip, laatste_fout
       FROM sites WHERE laatste_fout IS NOT NULL ORDER BY regio, volgorde`,
    ),
    db.prepare('SELECT COUNT(*) AS n FROM sites'),
    db.prepare(
      `SELECT sleutel, waarde FROM meta
       WHERE sleutel IN ('database_bytes', 'laatste_opschoning', 'archief', 'start', 'uit', 'alarm',
                         'geschreven')
          OR substr(sleutel, 1, 10) = 'gekoppeld_'`,
    ),
    db.prepare(
      `SELECT site_id, regio, COUNT(*) AS artikelen, MAX(laatste_gezien) AS laatste_gezien
       FROM eigen_artikelen GROUP BY site_id ORDER BY regio, site_id`,
    ),
    db.prepare(
      `SELECT dag, COUNT(*) AS apparaten, SUM(tv) AS tv FROM gebruik
       WHERE dag >= ?1 GROUP BY dag ORDER BY dag`,
    ).bind(dagTerug(34)),
    db.prepare('SELECT COUNT(DISTINCT apparaat) AS n FROM gebruik WHERE dag >= ?1').bind(dagTerug(6)),
    db.prepare('SELECT COUNT(DISTINCT apparaat) AS n FROM gebruik WHERE dag >= ?1').bind(dagTerug(29)),
    db.prepare(
      `SELECT regio, COUNT(DISTINCT apparaat) AS apparaten FROM gebruik
       WHERE dag >= ?1 GROUP BY regio ORDER BY apparaten DESC`,
    ).bind(dagTerug(29)),
  ]);
  const vandaag = nederlandseDag();
  const m = {};
  for (const r of meta.results) {
    try { m[r.sleutel] = JSON.parse(r.waarde); } catch { m[r.sleutel] = null; }
  }
  const bytes = m.database_bytes ?? null;
  return {
    laatste_ronde: rondes.results[0] ?? null,
    recente_rondes: rondes.results,
    bronnen: aantalSites.results[0]?.n ?? 0,
    bronnen_met_fout: fouten.results,
    database: {
      bytes,
      megabyte: bytes === null ? null : Math.round((bytes / 1048576) * 10) / 10,
      procent_van_gratis_limiet:
        bytes === null ? null : Math.round((bytes / D1_GRATIS_MAX_BYTES) * 1000) / 10,
    },
    bewaar_dagen: bewaarDagen(env),
    laatste_opschoning: m.laatste_opschoning ?? null,
    eigen_artikelen: eigen.results,
    gekoppeld: Object.fromEntries([...REGIOS].map((r) => [r, m[`gekoppeld_${r}`] ?? null])),
    archief: m.archief ?? null,
    // Hoeveel apparaten de site openden: vandaag, in de laatste 7 en 30 dagen, en per dag
    gebruik: {
      vandaag: perDag.results.find((r) => r.dag === vandaag)?.apparaten ?? 0,
      week: week.results[0]?.n ?? 0,
      maand: maand.results[0]?.n ?? 0,
      per_dag: perDag.results,
      per_regio: perRegio.results,
    },
    // Wie de rondes start: de bewaker van Cloudflare (met sleutel) of alleen GitHubs eigen schema.
    // Met de nachtpauze erbij: of het nu pauze is en wanneer de volgende ronde hoort te starten.
    start: {
      ingesteld: Boolean(env.START_TOKEN && env.START_REPO),
      ...(m.start ?? {}),
      nachtpauze: inNachtpauze(Date.now()),
      volgende: isoZonderMillis(new Date(volgendeRonde(Date.now()))),
    },
    // Bronnen die met JL_UIT zijn uitgezet: hoeveel, van welke uitgever en sinds wanneer
    uit: uitSamenvatting(m.uit),
    // Het alarm: welke problemen open staan, of ze gemeld zijn en wanneer er is gekeken
    alarm: alarmSamenvatting(m.alarm),
    // Hoeveel rijen er per dag (UTC) naar de database zijn geschreven, tegen de gratis grens
    geschreven: geschrevenSamenvatting(m.geschreven),
  };
}

function uitSamenvatting(uit) {
  const bronnen = Array.isArray(uit?.bronnen) ? uit.bronnen : [];
  const perConcern = new Map();
  for (const b of bronnen) {
    const sleutel = b.concern || b.site_id;
    if (!perConcern.has(sleutel)) perConcern.set(sleutel, { concern: sleutel, naam: b.concern_naam || sleutel, bronnen: 0 });
    perConcern.get(sleutel).bronnen += 1;
  }
  return {
    sinds: bronnen.length > 0 ? (uit.sinds ?? null) : null,
    bronnen: bronnen.length,
    per_concern: [...perConcern.values()].sort((a, b) => b.bronnen - a.bronnen),
    onbekend: Array.isArray(uit?.onbekend) ? uit.onbekend : [],
  };
}

/**
 * Welke bronnen uit staan. De scraper meldt dit aan het begin van elke ronde (JL_UIT), ook als
 * het er geen zijn. Een uitgezette bron verdwijnt uit `sites`: daarmee is hij weg van het bord en
 * uit alles wat daarvan is afgeleid. Zijn metingen blijven staan tot de bewaartermijn ze opruimt.
 * Staat een bron niet meer in de lijst, dan zet zijn eerstvolgende meting hem vanzelf terug.
 */
async function ontvangUit(env, ctx, data) {
  const bronnen = [];
  const gezien = new Set();
  for (const b of Array.isArray(data.bronnen) ? data.bronnen.slice(0, 3000) : []) {
    const siteId = tekst(b?.site_id, 80);
    if (!siteId || !/^[a-z0-9_]+$/.test(siteId) || gezien.has(siteId)) continue;
    gezien.add(siteId);
    bronnen.push({
      site_id: siteId, naam: tekst(b.naam, 120) || siteId, regio: tekst(b.regio, 20),
      soort: tekst(b.soort, 20), concern: tekst(b.concern, 40) || siteId,
      concern_naam: tekst(b.concern_naam, 60) || tekst(b.concern, 40) || siteId,
    });
  }
  const onbekend = (Array.isArray(data.onbekend) ? data.onbekend : []).slice(0, 20)
    .map((w) => tekst(w, 80)).filter(Boolean);
  const vorige = await leesMeta(env, 'uit');
  const ids = bronnen.map((b) => b.site_id).sort();
  const vorigeIds = (Array.isArray(vorige?.bronnen) ? vorige.bronnen : []).map((b) => b.site_id).sort();
  const zelfde = JSON.stringify(ids) === JSON.stringify(vorigeIds);

  let verwijderd = 0;
  if (ids.length > 0) {
    const uitkomst = await env.DB.prepare(
      'DELETE FROM sites WHERE site_id IN (SELECT value FROM json_each(?1))',
    ).bind(JSON.stringify(ids)).run();
    tel(env, uitkomst);
    verwijderd = uitkomst.meta?.changes ?? 0;
  }
  await zetMeta(env, 'uit', {
    sinds: zelfde && vorige?.sinds ? vorige.sinds : isoZonderMillis(new Date()),
    bronnen, onbekend,
  });
  // Het bord wordt uren bewaard. Verandert er iets, dan moet dat meteen te zien zijn.
  if (!zelfde || verwijderd > 0) await leegCache(ctx);
  return antwoord({ ok: true, uit: ids.length, verwijderd });
}

/** De regio's uit regios.json, met het aantal bronnen dat er nu voor is. De site toont alleen
 *  regio's met bronnen. */
async function regios(env) {
  const { results } = await env.DB.prepare(
    'SELECT regio, COUNT(*) AS bronnen FROM sites GROUP BY regio',
  ).all();
  const aantal = new Map(results.map((r) => [r.regio, r.bronnen]));
  return {
    regios: REGIO_LIJST.map((r) => ({
      id: r.id, naam: r.naam, bezit: r.bezit, dagblad: r.dagblad,
      eigen: r.eigen[0]?.site_id ?? null, bronnen: aantal.get(r.id) ?? 0,
    })),
  };
}

async function sites(env) {
  const db = env.DB;
  const sinds = dagenGeleden(7);
  const [bronnen, week] = await db.batch([
    db.prepare(
      `SELECT site_id, naam, regio, soort, ritme, volgorde, scrape_url,
              laatste_poging, laatste_tijdstip, laatste_aantal, laatste_fout
       FROM sites ORDER BY regio, volgorde`,
    ),
    // Hoe vaak het ophalen lukte in de afgelopen zeven dagen, per bron
    db.prepare(
      `SELECT site_id, COUNT(*) AS pogingen, SUM(succes) AS gelukt,
              ROUND(AVG(duur_seconden), 1) AS seconden
       FROM scrape_log WHERE ronde >= ?1 GROUP BY site_id`,
    ).bind(sinds),
  ]);
  const perSite = new Map(week.results.map((r) => [r.site_id, r]));
  const uit = await leesMeta(env, 'uit');
  return {
    sinds,
    // Bronnen die met JL_UIT zijn uitgezet: ze worden niet opgehaald en staan niet op het bord
    uitgezet: Array.isArray(uit?.bronnen) ? uit.bronnen : [],
    sites: bronnen.results.map((b) => {
      const w = perSite.get(b.site_id);
      return {
        ...b,
        week_pogingen: w?.pogingen ?? 0,
        week_gelukt: w?.gelukt ?? 0,
        gemiddeld_seconden: w?.seconden ?? null,
      };
    }),
  };
}

/**
 * Wat wij missen: elk verhaal dat de afgelopen 24 uur bij een concurrent in de lijst stond,
 * met het best passende artikel van onszelf en het oordeel van de koppelaar.
 */
async function missen(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return leesFout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const db = env.DB;
  const vanaf = urenGeleden(MISSEN_UREN);
  const [verhalen, eigen, gekoppeld] = await db.batch([
    db.prepare(
      `WITH recent AS (
         SELECT p.artikel_id, COUNT(DISTINCT p.site_id) AS bronnen, MIN(p.positie) AS beste,
                MAX(p.tijdstip) AS laatste, GROUP_CONCAT(DISTINCT s.naam) AS namen,
                MAX(CASE WHEN p.tijdstip = s.laatste_tijdstip THEN 1 ELSE 0 END) AS nu
         FROM posities p JOIN sites s ON s.site_id = p.site_id
         WHERE s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT} AND p.tijdstip >= ?2
         GROUP BY p.artikel_id)
       SELECT a.id, a.titel, a.url, a.premium, a.sectie, a.uitgever, a.eerste_gezien,
              r.bronnen, r.beste, r.laatste, r.namen, r.nu,
              k.score, k.oordeel,
              e.titel AS eigen_titel, e.url AS eigen_url, e.site_id AS eigen_site,
              COALESCE(e.publicatie_tijd, e.eerste_gezien) AS eigen_tijd
       FROM recent r
       JOIN artikelen a ON a.id = r.artikel_id
       LEFT JOIN oordelen k ON k.artikel_id = a.id AND k.regio = ?1
       LEFT JOIN eigen_artikelen e ON e.id = k.eigen_id
       ORDER BY r.nu DESC, r.bronnen DESC, r.beste, a.eerste_gezien DESC
       LIMIT 500`,
    ).bind(regio, vanaf),
    db.prepare(
      `SELECT site_id, COUNT(*) AS artikelen, MAX(laatste_gezien) AS laatste_gezien
       FROM eigen_artikelen WHERE regio = ?1 GROUP BY site_id`,
    ).bind(regio),
    db.prepare('SELECT waarde FROM meta WHERE sleutel = ?1').bind(`gekoppeld_${regio}`),
  ]);

  let gekoppeldOp = null;
  try { gekoppeldOp = JSON.parse(gekoppeld.results[0]?.waarde ?? 'null'); } catch { /* blijft leeg */ }

  return json({
    regio,
    vanaf,
    gekoppeld_op: gekoppeldOp,
    eigen_sites: eigen.results,
    verhalen: verhalen.results.map((v) => ({
      id: v.id, titel: v.titel, url: v.url, premium: v.premium === 1, sectie: v.sectie,
      uitgever: v.uitgever, eerste_gezien: v.eerste_gezien,
      bronnen: v.bronnen, beste: v.beste, laatste: v.laatste, nu: v.nu === 1,
      lijsten: v.namen ? v.namen.split(',') : [],
      oordeel: v.oordeel ?? null,
      score: v.score ?? null,
      eigen: v.eigen_url
        ? { titel: v.eigen_titel, url: v.eigen_url, site_id: v.eigen_site, tijd: v.eigen_tijd }
        : null,
    })),
  }, 200, CACHE_KOPPEN);
}

async function nu(env, url) {
  const regio = url.searchParams.get('regio') || 'alle';
  if (regio !== 'alle' && !REGIOS.has(regio)) {
    return leesFout(400, `regio moet ${[...REGIOS].map((r) => `'${r}'`).join(', ')} of 'alle' zijn.`);
  }
  const db = env.DB;
  const [bronnen, rijen, vorige] = await db.batch([
    db.prepare(
      `SELECT site_id, naam, regio, soort, ritme, scrape_url,
              laatste_poging, laatste_tijdstip, laatste_fout
       FROM sites WHERE (?1 = 'alle' OR regio = ?1) ORDER BY regio, volgorde`,
    ).bind(regio),
    db.prepare(
      `SELECT s.site_id, p.positie, a.id, a.titel, a.url, a.premium, a.sectie, a.uitgever,
              a.publicatie_tijd, a.eerste_gezien
       FROM sites s
       JOIN posities p ON p.site_id = s.site_id AND p.tijdstip = s.laatste_tijdstip
       JOIN artikelen a ON a.id = p.artikel_id
       WHERE (?1 = 'alle' OR s.regio = ?1)
       ORDER BY s.site_id, p.positie`,
    ).bind(regio),
    // De meting vóór de laatste, per bron: daarmee bepaalt de site stijgers en nieuwkomers.
    db.prepare(
      `SELECT s.site_id, p.tijdstip, p.positie, p.artikel_id
       FROM sites s
       JOIN posities p ON p.site_id = s.site_id AND p.tijdstip = (
         SELECT MAX(p2.tijdstip) FROM posities p2
         WHERE p2.site_id = s.site_id AND p2.tijdstip < s.laatste_tijdstip)
       WHERE (?1 = 'alle' OR s.regio = ?1)`,
    ).bind(regio),
  ]);

  const perSite = new Map();
  for (const r of rijen.results) {
    if (!perSite.has(r.site_id)) perSite.set(r.site_id, []);
    perSite.get(r.site_id).push({
      positie: r.positie, id: r.id, titel: r.titel, url: r.url, premium: r.premium === 1,
      sectie: r.sectie, uitgever: r.uitgever, publicatie_tijd: r.publicatie_tijd,
      eerste_gezien: r.eerste_gezien,
    });
  }
  const vorigePerSite = new Map();
  for (const r of vorige.results) {
    if (!vorigePerSite.has(r.site_id)) {
      vorigePerSite.set(r.site_id, { tijdstip: r.tijdstip, posities: {} });
    }
    vorigePerSite.get(r.site_id).posities[r.artikel_id] = r.positie;
  }
  const laatste = bronnen.results.reduce(
    (max, s) => (s.laatste_tijdstip && s.laatste_tijdstip > max ? s.laatste_tijdstip : max), '');

  return json({
    regio,
    bijgewerkt: laatste || null,
    sites: bronnen.results.map((s) => ({
      ...s,
      artikelen: perSite.get(s.site_id) ?? [],
      vorige: vorigePerSite.get(s.site_id) ?? null,
    })),
  }, 200, CACHE_KOPPEN);
}

async function patronen(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return leesFout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  let uitkomst = await leesMeta(env, `patronen_${regio}`);
  const teOud = !uitkomst || typeof uitkomst !== 'object' ||
    Date.parse(uitkomst.berekend_op) < Date.now() - PATRONEN_HOUDBAAR_UUR * 3600000;
  if (teOud) uitkomst = await berekenPatronen(env, regio);
  return json(uitkomst, 200, CACHE_KOPPEN);
}

async function posities(env, url) {
  const siteId = url.searchParams.get('site_id') || '';
  if (!/^[a-z0-9_]{1,80}$/.test(siteId)) return leesFout(400, 'site_id ontbreekt.');
  const vroegst = dagenGeleden(bewaarDagen(env));
  let sinds = url.searchParams.get('sinds') || dagenGeleden(2);
  if (!RONDE_PATROON.test(sinds)) {
    return leesFout(400, 'sinds moet de vorm 2026-12-01T00:00:00Z hebben.');
  }
  if (sinds < vroegst) sinds = vroegst;

  const db = env.DB;
  const [pos, art] = await db.batch([
    db.prepare(
      `SELECT tijdstip, positie, artikel_id FROM posities
       WHERE site_id = ?1 AND tijdstip >= ?2 ORDER BY tijdstip DESC, positie LIMIT 5000`,
    ).bind(siteId, sinds),
    db.prepare(
      `SELECT id, titel, url, premium, sectie, uitgever, publicatie_tijd,
              eerste_gezien, laatste_gezien
       FROM artikelen WHERE id IN (
         SELECT DISTINCT artikel_id FROM posities WHERE site_id = ?1 AND tijdstip >= ?2)`,
    ).bind(siteId, sinds),
  ]);
  return json({
    site_id: siteId,
    sinds,
    posities: pos.results,
    artikelen: art.results.map((a) => ({ ...a, premium: a.premium === 1 })),
  }, 200, CACHE_KOPPEN);
}

/**
 * Het verloop van één verhaal: per bron waar het in de lijst stond, elke meting van die bron met
 * de plek van het verhaal (of niets als het er toen niet in stond). Zo is te zien wanneer het
 * opkwam, hoe hoog het kwam en wanneer het uit een lijst verdween. De bronnen van alle regio's
 * doen mee: een verhaal van een dagblad staat vaak op pagina's in meer dan één regio.
 */
async function verloop(env, url) {
  const id = Number.parseInt(url.searchParams.get('id') || '', 10);
  if (!Number.isInteger(id) || id < 1) return leesFout(400, 'id ontbreekt.');
  const db = env.DB;
  const [art, pos] = await db.batch([
    db.prepare(
      `SELECT id, titel, url, premium, sectie, uitgever, publicatie_tijd, eerste_gezien, laatste_gezien
       FROM artikelen WHERE id = ?1`,
    ).bind(id),
    db.prepare(
      'SELECT site_id, tijdstip, positie FROM posities WHERE artikel_id = ?1 ORDER BY tijdstip LIMIT 4000',
    ).bind(id),
  ]);
  const artikel = art.results[0];
  if (!artikel) return leesFout(404, 'Dit verhaal is niet meer bekend.');

  const perBron = new Map();
  for (const p of pos.results) {
    if (!perBron.has(p.site_id)) perBron.set(p.site_id, new Map());
    perBron.get(p.site_id).set(p.tijdstip, p.positie);
  }
  const ids = [...perBron.keys()].slice(0, 80);
  let bronnen = [];
  if (ids.length > 0) {
    const lijst = JSON.stringify(ids);
    // Tot een dag na de laatste keer: zo is te zien dat het verhaal daarna uit de lijst was
    const tot = isoZonderMillis(new Date(Date.parse(artikel.laatste_gezien) + 86400000));
    const [namen, metingen] = await db.batch([
      db.prepare(
        'SELECT site_id, naam, regio, soort FROM sites WHERE site_id IN (SELECT value FROM json_each(?1))',
      ).bind(lijst),
      db.prepare(
        `SELECT site_id, ronde FROM scrape_log
         WHERE succes = 1 AND ronde >= ?2 AND ronde <= ?3
           AND site_id IN (SELECT value FROM json_each(?1))
         ORDER BY ronde LIMIT 20000`,
      ).bind(lijst, artikel.eerste_gezien, tot),
    ]);
    const rondes = new Map(ids.map((s) => [s, new Set(perBron.get(s).keys())]));
    for (const m of metingen.results) rondes.get(m.site_id)?.add(m.ronde);
    const naam = new Map(namen.results.map((s) => [s.site_id, s]));
    // Een bron die niet meer in `sites` staat is uitgezet of weggehaald en doet niet mee
    bronnen = ids.filter((siteId) => naam.has(siteId)).map((siteId) => {
      const plekken = perBron.get(siteId);
      const tijden = [...plekken.keys()].sort();
      const eerste = tijden[0];
      const laatste = tijden.at(-1);
      // Vanaf de eerste keer in de lijst tot en met één meting na de laatste keer
      const na = [...rondes.get(siteId)].filter((r) => r > laatste).sort()[0];
      const reeks = [...rondes.get(siteId)].filter((r) => r >= eerste && r <= (na ?? laatste)).sort()
        .map((r) => [r, plekken.get(r) ?? null]);
      const s = naam.get(siteId) || {};
      return {
        site_id: siteId, naam: s.naam || siteId, regio: s.regio || null, soort: s.soort || null,
        eerste, laatste, hoogste: Math.min(...plekken.values()), keren: plekken.size,
        nog_in_lijst: na === undefined, metingen: reeks,
      };
    }).sort((a, b) => (a.eerste < b.eerste ? -1 : a.eerste > b.eerste ? 1 : a.hoogste - b.hoogste));
  }
  return json({ artikel: { ...artikel, premium: artikel.premium === 1 }, bronnen }, 200, CACHE_KOPPEN);
}

/**
 * Net binnen: de verhalen die de uitgevers in de afgelopen twee dagen als nieuw toonden op de
 * pagina's van deze regio, het nieuwste eerst. Bij elk verhaal staat of het daarna in een
 * meest-gelezen-lijst is gekomen en wanneer.
 */
async function gepubliceerd(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return leesFout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const sinds = dagenGeleden(2);
  const db = env.DB;
  const [rijen, begin] = await db.batch([
    db.prepare(
      `SELECT g.sleutel, g.site_id, s.naam AS bron, s.soort, g.url, g.titel, g.premium, g.sectie,
              g.publicatie_tijd, g.publicatie_dag, g.eerste_gezien,
              a.id AS artikel_id, a.eerste_gezien AS in_lijst_sinds, a.laatste_gezien AS in_lijst_tot
       FROM gepubliceerd g
       JOIN sites s ON s.site_id = g.site_id
       LEFT JOIN artikelen a ON a.sleutel = g.sleutel
       WHERE g.regio = ?1 AND g.eerste_gezien >= ?2
       ORDER BY g.eerste_gezien DESC LIMIT 600`,
    ).bind(regio, sinds),
    db.prepare('SELECT MIN(eerste_gezien) AS eerste FROM gepubliceerd WHERE regio = ?1').bind(regio),
  ]);
  const verhalen = [];
  for (const r of rijen.results) {
    // Het tijdstip van de uitgever als dat er is. Een verhaal met alleen een datum van een eerdere
    // dag stond er al toen het meten begon: dat telt op die dag en niet op het moment van zien.
    let moment = r.eerste_gezien;
    let precisie = 'gezien';
    if (r.publicatie_tijd) {
      moment = r.publicatie_tijd;
      precisie = 'tijd';
    } else if (r.publicatie_dag && r.publicatie_dag < nederlandseDag(new Date(r.eerste_gezien))) {
      moment = `${r.publicatie_dag}T22:59:59Z`;
      precisie = 'dag';
    }
    if (moment < sinds) continue;
    verhalen.push({
      sleutel: r.sleutel, site_id: r.site_id, bron: r.bron || r.site_id, soort: r.soort || null,
      url: r.url, titel: r.titel, premium: r.premium === 1, sectie: r.sectie,
      moment, precisie, eerste_gezien: r.eerste_gezien,
      artikel_id: r.artikel_id ?? null, in_lijst_sinds: r.in_lijst_sinds ?? null,
      in_lijst_tot: r.in_lijst_tot ?? null,
    });
  }
  verhalen.sort((a, b) => (a.moment < b.moment ? 1 : a.moment > b.moment ? -1 : 0));
  return json({ regio, sinds, eerste_meting: begin.results[0]?.eerste ?? null, verhalen }, 200, CACHE_KOPPEN);
}

async function artikelen(env, url) {
  const ids = (url.searchParams.get('id') || '')
    .split(',').map((s) => Number.parseInt(s, 10)).filter((n) => Number.isInteger(n) && n > 0);
  if (ids.length === 0) return leesFout(400, 'id ontbreekt, bijvoorbeeld ?id=1,2,3.');
  if (ids.length > 90) return leesFout(400, 'Vraag hooguit 90 artikelen per keer op.');
  const vraagtekens = ids.map((_, i) => `?${i + 1}`).join(',');
  const { results } = await env.DB.prepare(
    `SELECT id, titel, url, site_id, premium, sectie, uitgever, publicatie_tijd,
            eerste_gezien, laatste_gezien, aantal_keren_gezien
     FROM artikelen WHERE id IN (${vraagtekens})`,
  ).bind(...ids).all();
  return json({ artikelen: results.map((a) => ({ ...a, premium: a.premium === 1 })) },
    200, CACHE_KOPPEN);
}
