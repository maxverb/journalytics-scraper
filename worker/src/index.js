/**
 * Journalytics Worker
 *
 * Schrijven (alleen de scraper, met wachtwoord):
 *   POST /ingest          de meest-gelezen-lijst van één bron
 *   POST /ingest/klaar    einde van een scrape-ronde: cache wordt geleegd
 *
 * Lezen (voor de site, antwoorden worden gecachet):
 *   GET /api/status                   laatste ronde, databasegrootte, bronnen met een fout
 *   GET /api/sites                    alle bronnen met hun laatste resultaat
 *   GET /api/nu?regio=west            de actuele lijst van elke bron in een regio
 *   GET /api/posities?site_id=...     verloop van één bron (&sinds=2026-12-01T00:00:00Z)
 *   GET /api/artikelen?id=1,2,3       artikelgegevens op id
 *
 * Elke nacht (cron) worden rijen ouder dan BEWAAR_DAGEN weggegooid.
 */

const RONDE_PATROON = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;
const REGIOS = new Set(['west', 'rijnmond']);
const D1_GRATIS_MAX_BYTES = 500 * 1024 * 1024;

// Antwoorden blijven in de Cloudflare-cache tot de volgende ronde ze leegt (of maximaal 3 uur).
// Browsers en andere tussenstations bewaren ze hooguit een minuut.
const CACHE_KOPPEN = {
  'Cache-Control': 'public, max-age=60',
  'Cloudflare-CDN-Cache-Control': 'max-age=10800',
  'Cache-Tag': 'data',
};

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const pad = url.pathname.replace(/\/+$/, '') || '/';
    try {
      if (request.method === 'OPTIONS') return antwoord(null, 204);

      if (pad === '/ingest' || pad === '/ingest/klaar') {
        if (request.method !== 'POST') return fout(405, 'Gebruik POST.');
        const geweigerd = await controleerWachtwoord(request, env);
        if (geweigerd) return geweigerd;
        const data = await leesJson(request);
        if (!data) return fout(400, 'Ongeldige JSON.');
        return pad === '/ingest' ? await ontvangBron(env, data) : await rondAf(env, ctx, data);
      }

      if (request.method !== 'GET' && request.method !== 'HEAD') return fout(405, 'Gebruik GET.');

      switch (pad) {
        case '/':
          return antwoord({
            naam: 'Journalytics',
            uitleg: 'Meest-gelezen-lijsten van de concurrenten van Omroep West en Rijnmond.',
            paden: ['/api/status', '/api/sites', '/api/nu?regio=west', '/api/nu?regio=rijnmond',
              '/api/posities?site_id=ad_rotterdam', '/api/artikelen?id=1,2,3'],
          }, 200, CACHE_KOPPEN);
        case '/api/status': return antwoord(await status(env), 200, CACHE_KOPPEN);
        case '/api/sites': return antwoord(await sites(env), 200, CACHE_KOPPEN);
        case '/api/nu': return await nu(env, url);
        case '/api/posities': return await posities(env, url);
        case '/api/artikelen': return await artikelen(env, url);
        default: return fout(404, 'Dit pad bestaat niet.');
      }
    } catch (e) {
      console.error(e);
      return fout(500, `Er ging iets mis: ${e.message}`);
    }
  },

  async scheduled(controller, env, ctx) {
    ctx.waitUntil(schoonOp(env, ctx));
  },
};

/* ───────────────────────── hulpjes ───────────────────────── */

function antwoord(data, statuscode = 200, extraKoppen = {}) {
  const koppen = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
    ...extraKoppen,
  };
  if (data === null) return new Response(null, { status: statuscode, headers: koppen });
  koppen['Content-Type'] = 'application/json; charset=utf-8';
  return new Response(JSON.stringify(data), { status: statuscode, headers: koppen });
}

function fout(statuscode, melding) {
  return antwoord({ fout: melding }, statuscode, { 'Cache-Control': 'no-store' });
}

async function leesJson(request) {
  try {
    const data = await request.json();
    return data && typeof data === 'object' ? data : null;
  } catch {
    return null;
  }
}

async function sha256(tekst) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(tekst));
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

async function controleerWachtwoord(request, env) {
  if (!env.INGEST_TOKEN) {
    return fout(503, 'INGEST_TOKEN is niet ingesteld. Draai de workflow "Worker uitrollen".');
  }
  const kop = request.headers.get('Authorization') || '';
  const gegeven = kop.startsWith('Bearer ') ? kop.slice(7) : '';
  // Vergelijk de hashes, zodat de tijd die het kost niets verraadt over het wachtwoord.
  const [a, b] = await Promise.all([sha256(gegeven), sha256(env.INGEST_TOKEN)]);
  let verschil = 0;
  for (let i = 0; i < a.length; i++) verschil |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return verschil === 0 ? null : fout(401, 'Onjuist wachtwoord.');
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

function bewaarDagen(env) {
  const n = parseInt(env.BEWAAR_DAGEN, 10);
  return Number.isFinite(n) && n >= 1 ? n : 30;
}

async function zetMeta(env, sleutel, waarde) {
  await env.DB.prepare(
    'INSERT INTO meta (sleutel, waarde) VALUES (?1, ?2) ' +
    'ON CONFLICT(sleutel) DO UPDATE SET waarde = excluded.waarde',
  ).bind(sleutel, JSON.stringify(waarde)).run();
}

async function leegCache(ctx) {
  try {
    if (ctx.cache && typeof ctx.cache.purge === 'function') {
      await ctx.cache.purge({ purgeEverything: true });
      return true;
    }
  } catch (e) {
    console.error('Cache legen mislukt:', e);
  }
  return false;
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
  if (!REGIOS.has(regio)) return fout(400, "site.regio moet 'west' of 'rijnmond' zijn.");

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
  const json = JSON.stringify(rijen);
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
      ).bind(json, siteId, ronde),
      db.prepare(
        `INSERT OR IGNORE INTO posities (site_id, tijdstip, positie, artikel_id)
         SELECT ?2, ?3, json_extract(j.value, '$.positie'), a.id
         FROM json_each(?1) AS j
         JOIN artikelen a ON a.sleutel = json_extract(j.value, '$.sleutel')`,
      ).bind(json, siteId, ronde),
    );
  }

  const uitkomsten = await db.batch(opdrachten);
  const grootte = uitkomsten.at(-1)?.meta?.size_after ?? null;
  return antwoord({ ok: true, site_id: siteId, opgeslagen: gelukt ? rijen.length : 0,
    database_bytes: grootte }, 200, { 'Cache-Control': 'no-store' });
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

  await zetMeta(env, 'database_bytes', uitkomst.meta?.size_after ?? null);
  const cacheGeleegd = await leegCache(ctx);
  return antwoord({ ok: true, ronde, cache_geleegd: cacheGeleegd }, 200,
    { 'Cache-Control': 'no-store' });
}

/* ───────────────────────── opschonen ───────────────────────── */

async function schoonOp(env, ctx) {
  const dagen = bewaarDagen(env);
  const grens = dagenGeleden(dagen);
  const db = env.DB;
  const [posities, artikelen, log, rondes] = await db.batch([
    db.prepare('DELETE FROM posities WHERE tijdstip < ?1').bind(grens),
    db.prepare('DELETE FROM artikelen WHERE laatste_gezien < ?1').bind(grens),
    db.prepare('DELETE FROM scrape_log WHERE ronde < ?1').bind(grens),
    db.prepare('DELETE FROM rondes WHERE ronde < ?1').bind(grens),
  ]);
  const tellingen = await db.batch([
    db.prepare('SELECT COUNT(*) AS n FROM posities'),
    db.prepare('SELECT COUNT(*) AS n FROM artikelen'),
  ]);
  const verslag = {
    op: isoZonderMillis(new Date()),
    bewaar_dagen: dagen,
    grens,
    verwijderd: {
      posities: posities.meta?.changes ?? 0,
      artikelen: artikelen.meta?.changes ?? 0,
      scrape_log: log.meta?.changes ?? 0,
      rondes: rondes.meta?.changes ?? 0,
    },
    over: {
      posities: tellingen[0].results?.[0]?.n ?? null,
      artikelen: tellingen[1].results?.[0]?.n ?? null,
    },
    database_bytes: rondes.meta?.size_after ?? null,
  };
  await zetMeta(env, 'laatste_opschoning', verslag);
  await zetMeta(env, 'database_bytes', verslag.database_bytes);
  await leegCache(ctx);
  console.log('Opgeschoond:', JSON.stringify(verslag));
  return verslag;
}

/* ───────────────────────── lezen ───────────────────────── */

async function leesMeta(env) {
  const { results } = await env.DB.prepare('SELECT sleutel, waarde FROM meta').all();
  const meta = {};
  for (const r of results) {
    try { meta[r.sleutel] = JSON.parse(r.waarde); } catch { meta[r.sleutel] = r.waarde; }
  }
  return meta;
}

async function status(env) {
  const db = env.DB;
  const [rondes, fouten, aantalSites] = await db.batch([
    db.prepare('SELECT * FROM rondes ORDER BY ronde DESC LIMIT 12'),
    db.prepare(
      `SELECT site_id, naam, regio, laatste_poging, laatste_tijdstip, laatste_fout
       FROM sites WHERE laatste_fout IS NOT NULL ORDER BY regio, volgorde`,
    ),
    db.prepare('SELECT COUNT(*) AS n FROM sites'),
  ]);
  const meta = await leesMeta(env);
  const bytes = meta.database_bytes ?? null;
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
    laatste_opschoning: meta.laatste_opschoning ?? null,
  };
}

async function sites(env) {
  const { results } = await env.DB.prepare(
    `SELECT site_id, naam, regio, soort, ritme, volgorde, scrape_url,
            laatste_poging, laatste_tijdstip, laatste_aantal, laatste_fout
     FROM sites ORDER BY regio, volgorde`,
  ).all();
  return { sites: results };
}

async function nu(env, url) {
  const regio = url.searchParams.get('regio') || 'alle';
  if (regio !== 'alle' && !REGIOS.has(regio)) {
    return fout(400, "regio moet 'west', 'rijnmond' of 'alle' zijn.");
  }
  const db = env.DB;
  const [bronnen, rijen] = await db.batch([
    db.prepare(
      `SELECT site_id, naam, regio, soort, ritme, scrape_url, laatste_tijdstip, laatste_fout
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
  const laatste = bronnen.results.reduce(
    (max, s) => (s.laatste_tijdstip && s.laatste_tijdstip > max ? s.laatste_tijdstip : max), '');
  return antwoord({
    regio,
    bijgewerkt: laatste || null,
    sites: bronnen.results.map((s) => ({ ...s, artikelen: perSite.get(s.site_id) ?? [] })),
  }, 200, CACHE_KOPPEN);
}

async function posities(env, url) {
  const siteId = url.searchParams.get('site_id') || '';
  if (!/^[a-z0-9_]{1,80}$/.test(siteId)) return fout(400, 'site_id ontbreekt.');
  const vroegst = dagenGeleden(bewaarDagen(env));
  let sinds = url.searchParams.get('sinds') || dagenGeleden(2);
  if (!RONDE_PATROON.test(sinds)) return fout(400, 'sinds moet de vorm 2026-12-01T00:00:00Z hebben.');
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
  return antwoord({
    site_id: siteId,
    sinds,
    posities: pos.results,
    artikelen: art.results.map((a) => ({ ...a, premium: a.premium === 1 })),
  }, 200, CACHE_KOPPEN);
}

async function artikelen(env, url) {
  const ids = (url.searchParams.get('id') || '')
    .split(',').map((s) => Number.parseInt(s, 10)).filter((n) => Number.isInteger(n) && n > 0);
  if (ids.length === 0) return fout(400, 'id ontbreekt, bijvoorbeeld ?id=1,2,3.');
  if (ids.length > 90) return fout(400, 'Vraag hooguit 90 artikelen per keer op.');
  const vraagtekens = ids.map((_, i) => `?${i + 1}`).join(',');
  const { results } = await env.DB.prepare(
    `SELECT id, titel, url, site_id, premium, sectie, uitgever, publicatie_tijd,
            eerste_gezien, laatste_gezien, aantal_keren_gezien
     FROM artikelen WHERE id IN (${vraagtekens})`,
  ).bind(...ids).all();
  return antwoord({ artikelen: results.map((a) => ({ ...a, premium: a.premium === 1 })) },
    200, CACHE_KOPPEN);
}
