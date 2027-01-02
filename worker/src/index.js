/**
 * Journalytics Worker
 *
 * Schrijven (alleen de scraper, met zijn eigen wachtwoord):
 *   POST /ingest          de meest-gelezen-lijst van één bron
 *   POST /ingest/klaar    einde van een scrape-ronde: cache wordt geleegd
 *   POST /ingest/eigen    alle artikelen die op een eigen site staan (voor "wat wij missen"),
 *                         met hun intro en trefwoorden als de scraper die heeft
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
 *   POST /api/login       { wachtwoord } → { token, geldig_tot, rol, regio }
 *   GET  /api/wie         { rol, regio } van deze inlog
 *   GET, POST /api/beheer de wachtwoorden per omroep, alleen voor de beheerder
 *   GET  /api/twijfel                 de twijfelgevallen van alle omroepen die deze inlog mag zien
 *   GET  /api/oordelen                wat de redactie ervan vond, en wat dat oplevert
 *   POST /api/oordeel                 { regio, artikel_id, eigen_id of eigen_url, antwoord }
 *
 * Lezen (de site, alleen met een geldige inlog):
 *   GET /api/nu?regio=west            actuele lijst per bron, plus de vorige meting
 *   GET /api/missen?regio=west        verhalen van concurrenten met het best passende eigen artikel
 *   GET /api/patronen?regio=west      patronen over de bewaartermijn (elke nacht berekend)
 *   GET /api/status                   laatste rondes, databasegrootte, bronnen met een fout
 *   GET /api/ritme                    of het verversen stilligt, waarom en tot wanneer
 *   GET /api/sites                    alle bronnen met hun laatste resultaat
 *   GET /api/posities?site_id=...     verloop van één bron (&sinds=2026-12-01T00:00:00Z)
 *   GET /api/artikelen?id=1,2,3       artikelgegevens op id
 *   GET /api/sinds?regio=west&sinds=...  wat er sinds dat moment in de lijsten stond, met de plek toen en nu
 *   GET /api/week?regio=west          elk verhaal dat de laatste zeven dagen in een lijst stond, om in te zoeken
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
 * Elke vijf minuten (cron) start de Worker overdag de snelle vergelijking (startSnel).
 * Elke tien minuten kijkt de bewaker of het tijd is voor een nieuwe ronde (bewaakRondes)
 * en of er iets mis is dat gemeld moet worden (bewaakAlarm, alarm.js).
 */

import { WorkerEntrypoint } from 'cloudflare:workers';
import { extraRonde, inNachtpauze, magStarten, remMorgen, remStand, stilstand, volgendeRonde } from './klok.js';
import {
  opmaak as alarmOpmaak, plat, problemen as alarmProblemen, werkBij as alarmWerkBij,
  STIL_MINUTEN as ALARM_STIL_MINUTEN,
} from './alarm.js';
// De regio's, één per omroep. De scraper leest hetzelfde bestand (regios.py) en de site vraagt
// ze hier op (/api/regios): een omroep toevoegen begint dus in regios.json.
import REGIO_LIJST from './regios.json';

const RONDE_PATROON = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;
const REGIOS = new Set(REGIO_LIJST.map((r) => r.id));
// Een omroep met twee eigen sites (Den Haag FM naast Omroep West, AT5 naast NH). De verhalen van
// zo'n nevensite zijn geen gemiste verhalen, maar het bord toont wel of de hoofdsite ze ook heeft.
const nevensites = (regio) => JSON.stringify(
  (REGIO_LIJST.find((r) => r.id === regio)?.eigen ?? []).slice(1).map((s) => s.site_id));
// Bronnen die op het bord staan maar geen ranglijst van lezers zijn: de eigen sites, en
// rubrieken die een redactie zelf vult ('trending'). Die tellen nergens mee als concurrent.
const GEEN_CONCURRENT = "('eigen', 'trending')";
// Voor foutmeldingen: "'west', 'rijnmond', ... of 'oost'"
const GEBRUIK_BEWAAR_DAGEN = 400;      // ruim een jaar, zodat een maand met dezelfde maand vorig jaar te vergelijken is
const TELLING_BEWAAR_DAGEN = 100;      // wat er gebruikt wordt (gebruik_tel): ruim drie maanden is genoeg om een lijn te zien
const TELLING_MAX_SOORTEN = 80;        // zoveel verschillende tellingen neemt de Worker per apparaat per dag aan
const ONDERWERPEN_MAX = 400;           // zoveel onderwerpen per regio bewaart de Worker (kansen.py stuurt er niet meer)
const REGIO_NAMEN = [...REGIOS].map((r) => `'${r}'`).join(', ').replace(/, ([^,]*)$/, ' of $1');
const D1_GRATIS_MAX_BYTES = 500 * 1024 * 1024;
const SESSIE_DAGEN = 30;
const MAX_INLOGPOGINGEN = 10;          // per adres per tien minuten
const PATRONEN_HOUDBAAR_UUR = 26;
const COLLEGA_UREN = 24;               // zo lang blijft een goed gelezen verhaal van een collega-omroep staan
const COLLEGA_MAX = 400;               // zoveel van die verhalen bewaart de Worker hooguit
const MISSEN_UREN = 24;                // hoe ver "wat wij missen" terugkijkt
const ONZE_LIJST_UREN = 48;            // hoe ver terug de site ziet wat er in onze eigen lijst stond
const KOPPEL_UREN = 48;                // welke verhalen van concurrenten de koppelaar bekijkt
const WEEK_DAGEN = 7;                  // hoe ver het zoeken op de site terugkijkt
const WEEK_VERS_UREN = 6;              // zo lang geldt de bewaarde lijst om in te zoeken
const SINDS_MAX_UREN = 97;              // hoe ver "Sinds je vorige dienst" terug kan: vier dagen, met een uur speling voor de zomertijd
const SINDS_MARGE_MINUTEN = 10;        // een ronde van 18:00 krijgt een tijdstip van even na 18:00 en hoort bij de stand van 18:00
const WEEK_MAX_VERHALEN = 5000;        // de lijst staat in één rij, en die mag van D1 hooguit 2 MB zijn
const EIGEN_DAGEN = 12;                // welke eigen artikelen daarbij meedoen
const OORDELEN = new Set(['gehad', 'twijfel', 'gemist']);
const ONDERWERPLABELS = new Set(['112', 'politiek', 'verkeer', 'sport', 'wonen', 'zorg', 'natuur']);
const LABEL_VENSTER = 3000;            // onder zoveel van de nieuwste verhalen zoekt de Worker wat nog geen label kreeg: ongeveer drie dagen
const ANTWOORDEN = new Set(['zelfde', 'anders', 'onbekend']);   // wat een redacteur van een paar vindt
const REDACTIE_DAGEN = 10;             // zo lang legt de Worker die antwoorden over de lijsten heen
const VOORBEELDEN_MAX = 400;           // zoveel beoordeelde paren krijgt taalmodel.py om van te leren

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
  '/api/twijfel': [],
  '/api/kansen': ['regio'],
  '/api/onderwerpen': ['regio'],
  '/api/experiment': ['regio'],
  '/api/gebruikscijfers': [],
  '/api/patronen': ['regio'],
  '/api/status': [],
  '/api/ritme': [],
  '/api/regios': [],
  '/api/sites': [],
  '/api/posities': ['site_id', 'sinds'],
  '/api/verloop': ['id'],
  '/api/gepubliceerd': ['regio'],
  '/api/artikelen': ['id'],
  '/api/week': ['regio'],
  '/api/sinds': ['regio', 'sinds'],
};

// Wat een omroep mist: met het wachtwoord van een omroep alleen voor de eigen regio (magMissers)
const ALLEEN_EIGEN = new Set(['/api/missen', '/api/kansen', '/api/sinds']);
// Hier gaan de antwoorden van de redactie overheen (metRedactie)
const MET_OORDEEL = new Set(['/api/missen', '/api/kansen', '/api/onderwerpen', '/api/sinds']);

/* ───────────────────────── de gecachete binnenkant ───────────────────────── */

export class Data extends WorkerEntrypoint {
  async fetch(request) {
    const geteld = metTeller(this.env);
    const uit = metKoppen(await leesAntwoord(geteld, new URL(request.url)), geteld);
    // Dit antwoord wordt bewaard tot de volgende ronde; wat het kostte telt dus één keer
    telSite(this.env, this.ctx, geteld);
    return uit;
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

const binnen = {
  async handel(request, env, ctx) {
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

      if (pad === '/ingest/experiment' && request.method === 'GET') {
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        const regio = url.searchParams.get('regio') || '';
        if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
        return antwoord({ regio, ...((await leesMeta(env, `experiment_${regio}`)) ?? {}) });
      }

      if (pad === '/ingest/taalmodel/werk' && request.method === 'GET') {
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        const deel = Number.parseInt(url.searchParams.get('deel'), 10);
        if (!(deel >= 0 && deel < MODEL_DELEN)) return fout(400, 'deel klopt niet.');
        return antwoord({ werk: (await leesMeta(env, `modelwerk_${deel}`)) ?? [] });
      }

      if (pad === '/ingest/onderwerpstof') {
        if (request.method !== 'GET') return fout(405, 'Gebruik GET.');
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        return await onderwerpstof(env);
      }

      if (pad === '/ingest/collega' && request.method === 'GET') {
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        return await collegastof(env);
      }

      if (pad === '/ingest/snel' && request.method === 'GET') {
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        return await leesSnel(env, url);
      }

      if (pad === '/ingest/voorbeelden') {
        if (request.method !== 'GET') return fout(405, 'Gebruik GET.');
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        return await voorbeelden(env);
      }

      if (pad === '/ingest/rooster') {
        if (request.method !== 'GET') return fout(405, 'Gebruik GET.');
        const geweigerd = await controleerScraper(request, env);
        if (geweigerd) return geweigerd;
        const rijen = await env.DB.prepare('SELECT site_id, laatste_poging FROM sites').all();
        return antwoord({
          laatste: Object.fromEntries(rijen.results.map((r) => [r.site_id, r.laatste_poging])),
          rem: await leesRem(env),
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
        return await SCHRIJFPADEN[pad](env, ctx, data);
      }

      if (pad === '/api/login') {
        if (request.method !== 'POST') return fout(405, 'Gebruik POST.');
        return await login(request, env);
      }

      if (pad === '/api/gebruik') {
        if (request.method !== 'POST') return fout(405, 'Gebruik POST.');
        const { geweigerd } = await wieIsDit(request, env);
        if (geweigerd) return geweigerd;
        return await meldGebruik(request, env);
      }

      if (pad === '/api/wie') {
        if (request.method !== 'GET') return fout(405, 'Gebruik GET.');
        const wie = await wieIsDit(request, env);
        return wie.geweigerd ?? antwoord({ rol: wie.rol, regio: wie.regio });
      }

      if (pad === '/api/beheer') {
        if (request.method !== 'GET' && request.method !== 'POST') return fout(405, 'Gebruik GET of POST.');
        const wie = await wieIsDit(request, env);
        if (wie.geweigerd) return wie.geweigerd;
        if (wie.rol !== 'beheer') return fout(403, 'Alleen de beheerder kan dit.');
        return await beheer(request, env);
      }

      if (pad === '/api/oordelen' || pad === '/api/oordeel') {
        const methode = pad === '/api/oordelen' ? 'GET' : 'POST';
        if (request.method !== methode) return fout(405, `Gebruik ${methode}.`);
        const wie = await wieIsDit(request, env);
        if (wie.geweigerd) return wie.geweigerd;
        if (methode === 'GET') return antwoord(await redactieStand(env, wie));
        const data = await leesJson(request);
        if (!data) return fout(400, 'Ongeldige JSON.');
        const regio = tekst(data.regio, 20);
        if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
        if (!magMissers(wie, regio)) return fout(403, 'Beoordelen kan alleen met het wachtwoord van die omroep.');
        return await bewaarOordeel(env, wie, regio, data);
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

      const wie = await wieIsDit(request, env);
      if (wie.geweigerd) return wie.geweigerd;
      const gevraagd = url.searchParams.get('regio') || '';
      if (ALLEEN_EIGEN.has(pad) && !magMissers(wie, gevraagd)) {
        return fout(403, 'Wat een omroep mist is alleen te zien met het wachtwoord van die omroep.');
      }

      // Leest de gecachete binnenkant niet (dan rekent dit verzoek zelf), dan telt dit verzoek
      // het lezen zelf; anders heeft de binnenkant het al bijgeschreven.
      const voorLezen = env.teller?.gelezen ?? 0;
      const gelezen = await lees(env, ctx, pad, url);
      if (env.teller && env.teller.gelezen - voorLezen >= TELLING_DREMPEL) {
        telSite(env.zonderTeller ?? env, ctx, { teller: { gelezen: env.teller.gelezen - voorLezen, n: 0 } });
      }
      // In de kop: wat het uitrekenen van dit antwoord kostte (bij een antwoord uit de cache: wat
      // het de eerste keer kostte)
      if (env.teller) env.teller.gelezen += Number(gelezen.headers.get(GELEZEN_KOP)) || 0;
      // Van een andere omroep: wel welke verhalen er leven, niet of die omroep ze heeft
      let inhoud = gelezen.body;
      if (pad === '/api/onderwerpen' && gelezen.ok && !magMissers(wie, gevraagd)) {
        const data = await gelezen.json();
        inhoud = JSON.stringify({
          ...data, onderwerpen: (data.onderwerpen || []).map((o) => ({ ...o, oordeel: null, eigen: null, collega: [] })),
        });
      } else if (pad === '/api/experiment' && gelezen.ok && !magMissers(wie, gevraagd)) {
        const data = await gelezen.json();
        inhoud = JSON.stringify({ ...data, collega: (data.collega || []).map((v) => ({ ...v, hier: null })) });
      } else if (pad === '/api/twijfel' && gelezen.ok) {
        // Alleen de omroepen waar deze inlog over gaat, en zonder wat al beoordeeld is
        const data = await gelezen.json();
        const klaar = await alBeoordeeld(env);
        inhoud = JSON.stringify({
          ...data,
          paren: data.paren.filter((p) => magMissers(wie, p.regio) && !klaar.has(`${p.regio}|${p.id}|${p.eigen.id}`)),
        });
      } else if (MET_OORDEEL.has(pad) && gelezen.ok) {
        const [rijen, snel] = await Promise.all([
          recentBeoordeeld(env, gevraagd), leesMeta(env, `snel_${gevraagd}`),
        ]);
        if (rijen.length > 0 || snel?.gehad?.length > 0) {
          // /api/sinds heeft dezelfde vorm als /api/missen: `verhalen` met een oordeel en ons artikel
          const vorm = pad === '/api/sinds' ? '/api/missen' : pad;
          inhoud = JSON.stringify(metRedactie(vorm, metSnel(vorm, await gelezen.json(), snel?.gehad ?? []), rijen));
        }
      }
      // Naar buiten toe nooit deelbaar cachen: het antwoord hoort bij een ingelogde bezoeker.
      return new Response(inhoud, {
        status: gelezen.status,
        headers: {
          ...CORS_KOPPEN,
          'Content-Type': gelezen.headers.get('Content-Type') || 'application/json; charset=utf-8',
          'Cache-Control': gelezen.ok ? 'private, max-age=30' : 'no-store',
          // Een andere inlog kan een ander antwoord krijgen: de browser mag ze niet verwisselen
          Vary: 'Authorization',
        },
      });
    } catch (e) {
      console.error(e);
      return fout(500, `Er ging iets mis: ${e.message}`);
    }
  },

  async scheduled(controller, env, ctx) {
    // Twee klokken (wrangler.toml): elke vijf minuten het startsein voor de snelle vergelijking en om
    // de andere keer de bewaker die rondes start, en één keer per nacht het opschonen.
    const geteld = metTeller(env);
    if (controller.cron === KLOK_CRON) {
      ctx.waitUntil(startSnel(env, controller.scheduledTime).catch((e) => console.error(e)));
      if (new Date(controller.scheduledTime).getUTCMinutes() % 10 >= 5) return;
      // Eerst rondes starten, dan kijken of er iets te melden is. Het een mag het ander niet breken.
      ctx.waitUntil((async () => {
        let geprobeerd = false;
        try { geprobeerd = await bewaakRondes(geteld, ctx, controller.scheduledTime) === true; } catch (e) { console.error(e); }
        try { await bewaakAlarm(geteld, ctx, controller.scheduledTime, geprobeerd); } catch (e) { console.error(e); }
        console.log(`Bewaker: ${geteld.teller.gelezen} rijen gelezen, ${geteld.teller.n} geschreven`);
      })());
    } else ctx.waitUntil(nachtwerk(geteld, ctx));
  },
};

export default {
  // Elk verzoek krijgt een eigen teller; het antwoord zegt in twee koppen hoeveel rijen het
  // verzoek las en schreef. De scraper telt die op per ronde (zie het hoofdstuk over tellen).
  async fetch(request, env, ctx) {
    const geteld = metTeller(env);
    return metKoppen(await binnen.handel(request, geteld, ctx), geteld);
  },
  scheduled: (controller, env, ctx) => binnen.scheduled(controller, env, ctx),
};

const SCHRIJFPADEN = {
  '/ingest': (env, ctx, data) => ontvangBron(env, data),
  '/ingest/klaar': (env, ctx, data) => rondAf(env, ctx, data),
  '/ingest/groot': (env, ctx, data) => ontvangGroot(env, data),
  '/ingest/eigen': (env, ctx, data) => ontvangEigen(env, data),
  '/ingest/koppelingen': (env, ctx, data) => ontvangKoppelingen(env, data),
  '/ingest/archief': (env, ctx, data) => meldArchief(env, data),
  '/ingest/kansen': (env, ctx, data) => ontvangKansen(env, data),
  '/ingest/experiment': (env, ctx, data) => ontvangExperiment(env, data),
  '/ingest/collega': (env, ctx, data) => ontvangCollega(env, data),
  '/ingest/uit': (env, ctx, data) => ontvangUit(env, ctx, data),
  '/ingest/alarm': (env, ctx, data) => ontvangAlarm(env, ctx, data),
  '/ingest/taalmodel': (env, ctx, data) => ontvangModeloordelen(env, data),
  '/ingest/onderwerplabels': (env, ctx, data) => ontvangOnderwerplabels(env, data),
  '/ingest/taalmodel/werk': (env, ctx, data) => bewaarModelwerk(env, data),
  '/ingest/taalmodel/klaar': (env, ctx, data) => modelKlaar(env, ctx, data),
  '/ingest/snelstof': (env, ctx, data) => bewaarSnelstof(env, data),
  '/ingest/snel': (env, ctx, data) => ontvangSnel(env, data),
  '/ingest/snel/werk': (env, ctx, data) => snelWerk(env, data),
  '/ingest/snel/model': (env, ctx, data) => ontvangSnelModel(env, data),
  '/ingest/snel/klaar': (env, ctx, data) => snelKlaar(env, data),
  '/ingest/leren': (env, ctx, data) => bewaarLeren(env, data),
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
      case '/api/twijfel': return await twijfel(env);
      case '/api/kansen': return await kansen(env, url);
      case '/api/onderwerpen': return await onderwerpen(env, url);
      case '/api/experiment': return await experiment(env, url);
      case '/api/gebruikscijfers': return json(await gebruikscijfers(env), 200, CACHE_KOPPEN);
      case '/api/patronen': return await patronen(env, url);
      case '/api/status': return json(await status(env), 200, CACHE_KOPPEN);
      case '/api/ritme': return json(await ritme(env), 200, { ...CACHE_KOPPEN, 'Cache-Control': 'public, max-age=300' });
      case '/api/regios': return json(await regios(env), 200, CACHE_KOPPEN);
      case '/api/sites': return json(await sites(env), 200, CACHE_KOPPEN);
      case '/api/posities': return await posities(env, url);
      case '/api/verloop': return await verloop(env, url);
      case '/api/gepubliceerd': return await gepubliceerd(env, url);
      case '/api/artikelen': return await artikelen(env, url);
      case '/api/week': return await week(env, url);
      case '/api/sinds': return await sinds(env, url);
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
  await env.DB.prepare(
    'INSERT INTO meta (sleutel, waarde) VALUES (?1, ?2) ' +
    'ON CONFLICT(sleutel) DO UPDATE SET waarde = excluded.waarde',
  ).bind(sleutel, JSON.stringify(waarde)).run();
}

/* ───────────────────────── gelezen en geschreven rijen tellen ─────────────────────────
 *
 * Cloudflare rekent bij D1 in rijen. Gratis zijn er per dag 5 miljoen gelezen en 100.000
 * geschreven rijen; de dag loopt van 00:00 tot 00:00 UTC. Is een van de twee op, dan weigert D1
 * de rest van die dag alle opdrachten: de site is dan leeg en elke ronde mislukt, tot 01:00
 * (in de zomer 02:00) Nederlandse tijd. Op 23 december 2026 gebeurde dat om 18:00 met de gelezen
 * rijen. Gelezen telt elke rij die een opdracht langsloopt, ook als hij niet in het antwoord
 * komt; geschreven telt elke INSERT, UPDATE en DELETE, met een extra rij per index.
 * (developers.cloudflare.com/d1/platform/pricing, nagelezen op 23 december 2026.)
 *
 * D1 meldt bij elke opdracht hoeveel rijen hij las en schreef. Alles loopt hier via een omhulsel
 * om de database dat dat optelt (telDb). Elk antwoord zegt het in de koppen X-Gelezen en
 * X-Geschreven. Per dag wordt het bijgehouden in één rij van de tabel meta (telling_<dag>):
 *   scraper   wat de verzoeken van de scraper kostten; hij telt de koppen van een ronde op en
 *             geeft het totaal mee met /ingest/klaar. Zo kost het tellen niets extra.
 *   site      wat het uitrekenen van een antwoord voor de site kostte. Dat gebeurt één keer per
 *             adres per ronde (daarna komt het uit de cache) en wordt dan meteen bijgeschreven.
 *   bewaker   de controle van het alarm, twee keer per uur
 *   nacht     het opschonen
 *   taalmodel wat de stap met het taalmodel na een ronde kostte
 *   snel      de vergelijking tussen twee rondes, als er iets nieuws van ons was
 * Niet meegeteld: een ronde die halverwege afbreekt en verzoeken die bijna niets kosten. Het
 * getal van Cloudflare zelf staat in het dashboard, bij de database onder Metrics.
 */
const D1_GRATIS = { gelezen: 5000000, geschreven: 100000 };
const GESCHREVEN_KOP = 'X-Geschreven';
const GELEZEN_KOP = 'X-Gelezen';
const TELLING_DAGEN = 10;
// Een verzoek van de site dat minder kost dan dit wordt niet bijgeschreven: het bijschrijven
// zelf kost ook een rij
const TELLING_DREMPEL = 50;
const TELLING_SOORTEN = ['scraper', 'site', 'bewaker', 'nacht', 'taalmodel', 'snel'];

/**
 * Dezelfde omgeving, met een database die bijhoudt hoeveel rijen dit verzoek las en schreef.
 * Elke opdracht loopt via dit omhulsel; D1 zelf ziet de echte opdrachten.
 */
function metTeller(env) {
  if (env.teller) return env;
  const teller = { n: 0, gelezen: 0 };
  return Object.create(env, {
    teller: { value: teller }, DB: { value: telDb(env.DB, teller) }, zonderTeller: { value: env },
  });
}

function telDb(db, teller) {
  const echt = new WeakMap();           // omhulsel → de opdracht van D1 zelf
  const noteer = (uitkomst) => {
    for (const u of [uitkomst].flat()) {
      teller.n += Number(u?.meta?.rows_written) || 0;
      teller.gelezen += Number(u?.meta?.rows_read) || 0;
    }
    return uitkomst;
  };
  const hul = (opdracht) => {
    const omhulsel = {
      bind: (...waarden) => hul(opdracht.bind(...waarden)),
      run: async () => noteer(await opdracht.run()),
      all: async () => noteer(await opdracht.all()),
      raw: (...a) => opdracht.raw(...a),
      // first() geeft geen telling terug; via all() wel. Alleen gebruikt voor één rij.
      first: async (kolom) => {
        const rij = noteer(await opdracht.all()).results?.[0] ?? null;
        return kolom && rij ? rij[kolom] ?? null : rij;
      },
    };
    echt.set(omhulsel, opdracht);
    return omhulsel;
  };
  return {
    prepare: (sql) => hul(db.prepare(sql)),
    batch: async (opdrachten) => noteer(await db.batch(opdrachten.map((o) => echt.get(o) ?? o))),
    exec: (...a) => db.exec(...a),
  };
}

/** Schrijft bij wat een verzoek van de site las en schreef, na het antwoord en alleen als het de
    moeite is. */
function telSite(env, ctx, geteld) {
  const { gelezen, n } = geteld.teller;
  if (gelezen + n < TELLING_DREMPEL) return;
  const werk = telDag(env, 'site', gelezen, n).catch((e) => console.error('Telling van de site mislukt:', e));
  if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(werk);
}

/** Zet op een antwoord hoeveel rijen het verzoek las en schreef. Mag het antwoord nooit breken. */
function metKoppen(antwoordObject, env) {
  try {
    antwoordObject.headers.set(GESCHREVEN_KOP, String(env.teller?.n ?? 0));
    antwoordObject.headers.set(GELEZEN_KOP, String(env.teller?.gelezen ?? 0));
  } catch (e) { /* een antwoord met vaste koppen: dan zonder telling */ }
  return antwoordObject;
}

const utcDag = (moment = new Date()) => new Date(moment).toISOString().slice(0, 10);

/**
 * Zet rijen bij de telling van vandaag (UTC). `soort` is een van TELLING_SOORTEN. Het optellen
 * gebeurt in één opdracht in de database, zodat twee verzoeken tegelijk elkaar niet overschrijven.
 * Mag nooit iets breken: wie dit aanroept vangt de fout af of laat hem lopen in waitUntil.
 */
async function telDag(env, soort, gelezen, geschreven, rondes = 0) {
  if (!TELLING_SOORTEN.includes(soort)) return;
  const erbij = [
    [`gelezen_${soort}`, Math.max(0, Math.round(Number(gelezen) || 0))],
    [`geschreven_${soort}`, Math.max(0, Math.round(Number(geschreven) || 0))],
    ['rondes', Math.max(0, Math.round(Number(rondes) || 0))],
  ].filter(([, n]) => n > 0);
  if (!erbij.length) return;
  let waarde = 'meta.waarde';
  erbij.forEach(([veld], i) => {
    waarde = `json_set(${waarde}, '$.${veld}', COALESCE(json_extract(meta.waarde, '$.${veld}'), 0) + ?${i + 3})`;
  });
  const db = env.DB;
  await db.batch([
    db.prepare(
      `INSERT INTO meta (sleutel, waarde) VALUES (?1, ?2)
       ON CONFLICT(sleutel) DO UPDATE SET waarde = ${waarde}`,
    ).bind(`telling_${utcDag()}`, JSON.stringify(Object.fromEntries(erbij)), ...erbij.map(([, n]) => n)),
    // Sinds wanneer er geteld wordt: de eerste dag is dus niet compleet
    db.prepare('INSERT OR IGNORE INTO meta (sleutel, waarde) VALUES (?1, ?2)')
      .bind('tellen_sinds', JSON.stringify(isoZonderMillis(new Date()))),
  ]);
}

/** De opdracht die de tellingen van de laatste dagen leest (een handvol rijen). */
function tellingOpdracht(db) {
  return db.prepare(
    "SELECT sleutel, waarde FROM meta WHERE (sleutel >= 'telling_' AND sleutel < 'telling_~') OR sleutel = 'tellen_sinds'",
  );
}

/** De telling voor het statusscherm en het alarm: per dag gelezen en geschreven, tegen de grens. */
function tellingSamenvatting(rijen, moment = Date.now()) {
  let sinds = null;
  const dagen = [];
  for (const r of rijen ?? []) {
    let w = null;
    try { w = JSON.parse(r.waarde); } catch { /* onleesbaar: overslaan */ }
    if (r.sleutel === 'tellen_sinds') { sinds = typeof w === 'string' ? w : null; continue; }
    if (!w || typeof w !== 'object') continue;
    const getal = (veld) => Number(w[veld]) || 0;
    const per = (wat) => Object.fromEntries(TELLING_SOORTEN.map((s_) => [s_, getal(`${wat}_${s_}`)]));
    const gelezen = per('gelezen');
    const geschreven = per('geschreven');
    dagen.push({
      dag: r.sleutel.slice('telling_'.length),
      gelezen: Object.values(gelezen).reduce((a, b) => a + b, 0),
      geschreven: Object.values(geschreven).reduce((a, b) => a + b, 0),
      rondes: getal('rondes'),
      gelezen_door: gelezen,
      geschreven_door: geschreven,
    });
  }
  dagen.sort((a, b) => a.dag.localeCompare(b.dag));
  const dag = utcDag(moment);
  const leeg = Object.fromEntries(TELLING_SOORTEN.map((s_) => [s_, 0]));
  const vandaag = dagen.find((d) => d.dag === dag)
    ?? { dag, gelezen: 0, geschreven: 0, rondes: 0, gelezen_door: leeg, geschreven_door: leeg };
  // Een dag telt als heel als hij na de dag ligt waarop het tellen begon
  const heel = dagen.filter((d) => d.dag < dag && (!sinds || d.dag > sinds.slice(0, 10)));
  return { grens: D1_GRATIS, sinds, vandaag, vorige: heel.at(-1) ?? null, dagen: dagen.slice(-TELLING_DAGEN) };
}

/** De stand van de rem (klok.js) op dit moment. Lukt het lezen niet, dan geen rem: de telling mag de
    rondes niet stilleggen. */
async function leesRem(env, moment = Date.now()) {
  try {
    return remStand(tellingSamenvatting((await tellingOpdracht(env.DB).all()).results, moment), moment);
  } catch (e) {
    console.error('De rem lezen mislukt:', e);
    return 0;
  }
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

/* Wie mag wat. Er zijn drie soorten inlog:
 *
 *   beheer    BEHEER_WACHTWOORD (secret JOURNALYTICS_BEHEER). Ziet alles en maakt in het
 *             beheerscherm van de site de wachtwoorden per omroep.
 *   gedeeld   KIJK_WACHTWOORD (secret JOURNALYTICS_WACHTWOORD), het oude wachtwoord voor iedereen.
 *             Ziet alles, maar kan niets beheren. De beheerder zet het uit zodra elke omroep een
 *             eigen wachtwoord heeft.
 *   omroep    een eigen wachtwoord per regio. Ziet de lijsten van alle regio's, maar de kansen,
 *             "wat wij missen" en het oordeel of de omroep een verhaal heeft alleen van de eigen.
 *
 * De wachtwoorden per omroep staan als gezouten afdruk in één rij van `meta` ('toegang'), met een
 * versienummer. Dat nummer zit ook in de sessie: een nieuw wachtwoord of intrekken maakt het
 * nummer hoger, en dan vervallen de inlogs van die ene omroep. De beheerder kiest het wachtwoord
 * zelf; bij de afdruk hoort dan een geheim dat niet in de database staat (zie afdrukGekozen). Een
 * wachtwoord dat de Worker maakte (bijna tachtig bits toeval) heeft dat niet nodig. */

const TOEGANG_VERS_MS = 60000;         // zo lang onthoudt een Worker wie er toegang heeft
const TEKENS = 'abcdefghjkmnpqrstuvwxyz23456789';    // zonder letters en cijfers die op elkaar lijken
let toegangBewaard = null;

async function leesToegang(env, vers = false) {
  if (!vers && toegangBewaard && Date.now() - toegangBewaard.op < TOEGANG_VERS_MS) return toegangBewaard.stand;
  const ruw = await leesMeta(env, 'toegang');
  const stand = {
    gedeeld_uit: ruw?.gedeeld_uit === true,
    omroepen: ruw?.omroepen && typeof ruw.omroepen === 'object' ? ruw.omroepen : {},
  };
  toegangBewaard = { op: Date.now(), stand };
  return stand;
}

async function bewaarToegang(env, stand) {
  await zetMeta(env, 'toegang', stand);
  toegangBewaard = { op: Date.now(), stand };
}

function nieuwWachtwoord() {
  const uit = [];
  while (uit.length < 16) {
    for (const b of crypto.getRandomValues(new Uint8Array(32))) {
      // Bytes boven het laatste hele veelvoud weggooien, anders komen sommige tekens vaker voor
      if (b < 256 - (256 % TEKENS.length) && uit.length < 16) uit.push(TEKENS[b % TEKENS.length]);
    }
  }
  return uit.join('').match(/.{4}/g).join('-');
}

/** Een wachtwoord zoals iemand het overtypt: hoofdletters, spaties en streepjes maken niet uit. */
const kaalWachtwoord = (w) => String(w).toLowerCase().replace(/[^a-z0-9]/g, '');
const afdruk = (zout, wachtwoord) => sha256(`${zout}:${kaalWachtwoord(wachtwoord)}`);

/** Een wachtwoord dat de beheerder zelf koos telt precies zoals het getypt is, op spaties eromheen na.
    Zo'n wachtwoord is wel te raden voor wie de database in handen krijgt. Daarom gaat er een geheim
    door de afdruk dat niet in de database staat. */
const gekozenWachtwoord = (w) => String(w).normalize('NFC').trim();
const afdrukGekozen = (env, zout, wachtwoord) => hmac(`journalytics-omroep:${env.INGEST_TOKEN}`, `${zout}:${gekozenWachtwoord(wachtwoord)}`);
const MIN_GEKOZEN = 10;
const MAX_GEKOZEN = 100;

/** Wat er mis is met een zelfgekozen wachtwoord, of null. Meer omroepen mogen hetzelfde hebben: wie
    ermee inlogt kiest dan zijn omroep. Alleen dat van de beheerder mag niet, want dan zou de hele
    redactie beheerder zijn. */
async function bezwaarTegen(env, wachtwoord) {
  if (!env.INGEST_TOKEN) return 'De Worker mist een geheim. Start Worker uitrollen opnieuw.';
  if (wachtwoord.length < MIN_GEKOZEN) return `Kies een wachtwoord van minstens ${MIN_GEKOZEN} tekens.`;
  if (wachtwoord.length > MAX_GEKOZEN) return `Kies een wachtwoord van hoogstens ${MAX_GEKOZEN} tekens.`;
  if (env.BEHEER_WACHTWOORD && await gelijk(wachtwoord, gekozenWachtwoord(env.BEHEER_WACHTWOORD))) {
    return 'Dit is jouw beheerderswachtwoord. Daarmee zou deze redactie ook beheerder zijn.';
  }
  return null;
}

/** De sleutel waarmee een sessie getekend wordt. Verandert het beheerders- of het gedeelde
    wachtwoord, dan vervallen de inlogs daarmee vanzelf; die van de omroepen blijven geldig. */
function sessieSleutel(env, rol) {
  const geheim = rol === 'gedeeld' ? env.KIJK_WACHTWOORD : rol === 'beheer' ? env.BEHEER_WACHTWOORD : '';
  return `journalytics-${rol === 'gedeeld' ? 'sessie' : rol}:${geheim}:${env.INGEST_TOKEN || ''}`;
}

/** Maakt een sessie. De gedeelde inlog houdt zijn oude vorm (v1), zodat wie al ingelogd was dat blijft. */
async function maakSessie(env, wie) {
  const verloopt = Math.floor(Date.now() / 1000) + SESSIE_DAGEN * 86400;
  const basis = wie.rol === 'gedeeld' ? `v1.${verloopt}`
    : `v2.${verloopt}.${wie.rol}.${wie.regio ?? ''}.${wie.versie ?? 0}`;
  return { token: `${basis}.${await hmac(sessieSleutel(env, wie.rol), basis)}`, verloopt };
}

/** Wie er bij deze sessie hoort: { rol, regio }. Of { geweigerd } met het antwoord. */
async function wieIsDit(request, env) {
  const nee = { geweigerd: fout(401, 'Log in om Journalytics te bekijken.') };
  const token = bearer(request);
  const punt = token.lastIndexOf('.');
  const basis = token.slice(0, Math.max(0, punt));
  const delen = basis.split('.');
  let wie = null;
  if (delen[0] === 'v1' && delen.length === 2) wie = { rol: 'gedeeld', regio: null };
  if (delen[0] === 'v2' && delen.length === 5) {
    if (delen[2] === 'beheer') wie = { rol: 'beheer', regio: null };
    if (delen[2] === 'omroep' && REGIOS.has(delen[3])) wie = { rol: 'omroep', regio: delen[3], versie: delen[4] };
  }
  if (!wie || !/^\d{9,11}$/.test(delen[1]) || Number(delen[1]) <= Date.now() / 1000) return nee;
  if (wie.rol === 'gedeeld' && !env.KIJK_WACHTWOORD) return nee;
  if (wie.rol === 'beheer' && !env.BEHEER_WACHTWOORD) return nee;
  if (wie.rol === 'omroep' && !env.INGEST_TOKEN) return nee;
  if (!(await gelijk(token.slice(punt + 1), await hmac(sessieSleutel(env, wie.rol), basis)))) return nee;
  if (wie.rol === 'beheer') return wie;

  let stand;
  try {
    stand = await leesToegang(env);
  } catch (e) {
    // De database geeft geen antwoord (een storing of de daglimiet). De handtekening klopt, dus wie
    // was ingelogd blijft dat: anders vliegt bij elke storing iedereen eruit. Intrekken werkt dan
    // pas weer als de database terug is.
    console.error('Toegang niet te lezen:', e);
    stand = toegangBewaard?.stand;
    if (!stand) return wie;
  }
  if (wie.rol === 'gedeeld') return stand.gedeeld_uit ? nee : wie;
  const omroep = stand.omroepen[wie.regio];
  return omroep?.hash && String(omroep.versie) === wie.versie ? wie : nee;
}

/** Mag deze bezoeker zien wat deze omroep mist? */
const magMissers = (wie, regio) => wie.rol !== 'omroep' || wie.regio === regio;

async function login(request, env) {
  if (!env.KIJK_WACHTWOORD && !env.BEHEER_WACHTWOORD) {
    return fout(503, 'Er is nog geen wachtwoord ingesteld voor Journalytics.');
  }
  const adres = request.headers.get('CF-Connecting-IP') || 'onbekend';
  const sleutel = (await sha256(`${adres}:${env.INGEST_TOKEN || ''}`)).slice(0, 24);
  const venster = Math.floor(Date.now() / 600000);

  const eerder = await env.DB.prepare(
    'SELECT n FROM inlogpogingen WHERE wie = ?1 AND venster = ?2',
  ).bind(sleutel, venster).first();
  if (eerder && eerder.n >= MAX_INLOGPOGINGEN) {
    return fout(429, 'Te veel pogingen. Probeer het over tien minuten opnieuw.');
  }

  const data = await leesJson(request);
  const gegeven = typeof data?.wachtwoord === 'string' ? data.wachtwoord.slice(0, 200) : '';
  const passend = gegeven ? await wieHoortBij(env, gegeven) : [];
  // Hebben meer omroepen dit wachtwoord, dan stuurt de site in tweede instantie mee welke het is
  const wie = passend.length > 1 && data.regio !== undefined
    ? passend.find((w) => w.regio === data.regio) : passend[0];
  if (!wie) {
    await env.DB.prepare(
      `INSERT INTO inlogpogingen (wie, venster, n) VALUES (?1, ?2, 1)
       ON CONFLICT(wie, venster) DO UPDATE SET n = n + 1`,
    ).bind(sleutel, venster).run();
    return fout(401, 'Dat wachtwoord klopt niet.');
  }
  if (passend.length > 1 && data.regio === undefined) {
    return antwoord({
      fout: 'Meer omroepen gebruiken dit wachtwoord. Ververs de pagina en kies je omroep.',
      kies: passend.map((w) => ({ id: w.regio, naam: REGIO_LIJST.find((r) => r.id === w.regio).naam })),
    }, 409);
  }
  const { token, verloopt } = await maakSessie(env, wie);
  return antwoord({
    token, geldig_tot: isoZonderMillis(new Date(verloopt * 1000)), rol: wie.rol, regio: wie.regio,
  });
}

/** Bij wie hoort dit wachtwoord? Een lijst: leeg als het nergens bij hoort, en meer dan één als
    omroepen hetzelfde wachtwoord hebben. Is het ook het gedeelde wachtwoord, dan gaat dat voor
    zolang het aanstaat. */
async function wieHoortBij(env, gegeven) {
  if (env.BEHEER_WACHTWOORD && await gelijk(gegeven, env.BEHEER_WACHTWOORD)) return [{ rol: 'beheer', regio: null }];
  const stand = await leesToegang(env, true);
  if (!stand.gedeeld_uit && env.KIJK_WACHTWOORD && await gelijk(gegeven, env.KIJK_WACHTWOORD)) {
    return [{ rol: 'gedeeld', regio: null }];
  }
  if (!env.INGEST_TOKEN) return [];      // zonder dat geheim is een sessie van een omroep niet veilig te tekenen
  const uit = [];
  for (const [regio, o] of Object.entries(stand.omroepen)) {
    if (!REGIOS.has(regio) || !o?.hash) continue;
    const zijn = o.gekozen ? await afdrukGekozen(env, o.zout, gegeven) : await afdruk(o.zout, gegeven);
    if (await gelijk(zijn, o.hash)) {
      uit.push({ rol: 'omroep', regio, versie: o.versie });
    }
  }
  return uit;
}

/** Het beheerscherm. GET: welke omroepen een wachtwoord hebben. POST: { actie, regio } of
    { actie: 'gedeeld', aan }. Bij 'nieuw' geeft de beheerder zelf een wachtwoord mee. Zonder
    wachtwoord maakt de Worker er een; dat staat één keer in het antwoord en is daarna nergens meer
    te lezen. */
async function beheer(request, env) {
  const stand = structuredClone(await leesToegang(env, true));
  let wachtwoord = null;
  if (request.method === 'POST') {
    const data = await leesJson(request);
    if (data?.actie === 'gedeeld' && typeof data.aan === 'boolean') {
      stand.gedeeld_uit = !data.aan;
    } else if ((data?.actie === 'nieuw' || data?.actie === 'intrekken') && REGIOS.has(data.regio)) {
      const versie = (Number(stand.omroepen[data.regio]?.versie) || 0) + 1;
      if (data.actie === 'nieuw' && data.wachtwoord !== undefined) {
        const gekozen = typeof data.wachtwoord === 'string' ? gekozenWachtwoord(data.wachtwoord) : '';
        const bezwaar = await bezwaarTegen(env, gekozen);
        if (bezwaar) return fout(400, bezwaar);
        const zout = hex(crypto.getRandomValues(new Uint8Array(16)).buffer);
        stand.omroepen[data.regio] = {
          versie, zout, gekozen: true, hash: await afdrukGekozen(env, zout, gekozen), gemaakt: isoZonderMillis(new Date()),
        };
      } else if (data.actie === 'nieuw') {
        wachtwoord = nieuwWachtwoord();
        const zout = hex(crypto.getRandomValues(new Uint8Array(16)).buffer);
        stand.omroepen[data.regio] = {
          versie, zout, hash: await afdruk(zout, wachtwoord), gemaakt: isoZonderMillis(new Date()),
        };
      } else {
        stand.omroepen[data.regio] = { versie };       // het nummer blijft, zodat oude inlogs nooit terugkomen
      }
    } else {
      return fout(400, 'Onbekende opdracht.');
    }
    await bewaarToegang(env, stand);
  }
  return antwoord({
    ...(wachtwoord ? { wachtwoord } : {}),
    gedeeld: { ingesteld: Boolean(env.KIJK_WACHTWOORD), aan: Boolean(env.KIJK_WACHTWOORD) && !stand.gedeeld_uit },
    omroepen: REGIO_LIJST.map((r) => ({
      id: r.id, naam: r.naam, heeft: Boolean(stand.omroepen[r.id]?.hash), gemaakt: stand.omroepen[r.id]?.gemaakt ?? null,
    })),
  });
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

/** Wat de site meestuurt als telling: een plat lijstje 'wat' → 'hoe vaak vandaag'. Alles wat er
    niet uitziet als een telling valt weg, zodat er nooit iets anders in de database komt dan
    korte vaste namen en getallen: geen kop, geen zoekwoord, geen adres. */
function schoneTellingen(ruw) {
  if (!ruw || typeof ruw !== 'object' || Array.isArray(ruw)) return null;
  const uit = {};
  let n = 0;
  for (const [wat, keer] of Object.entries(ruw)) {
    if (n >= TELLING_MAX_SOORTEN) break;
    if (!/^[a-z0-9]+(?:[:_-][a-z0-9]+){0,4}$/.test(wat) || wat.length > 40) continue;
    const getal = Math.floor(Number(keer));
    if (!Number.isFinite(getal) || getal < 1) continue;
    uit[wat] = Math.min(getal, 100000);
    n += 1;
  }
  return n > 0 ? uit : null;
}

async function meldGebruik(request, env) {
  const data = await leesJson(request);
  const apparaat = typeof data?.apparaat === 'string' ? data.apparaat : '';
  if (!/^[A-Za-z0-9-]{16,64}$/.test(apparaat)) return fout(400, 'Onbekend apparaat.');
  const regio = REGIOS.has(data?.regio) ? data.regio : 'onbekend';
  const sleutel = (await sha256(`${apparaat}:${env.INGEST_TOKEN || ''}`)).slice(0, 24);
  // Met tellingen erbij: wat dit apparaat vandaag in deze regio gebruikte. De site stuurt telkens
  // de stand van de hele dag, dus de rij wordt vervangen en niet opgeteld: één rij per apparaat
  // per dag per regio, hoe vaak de site ook meldt.
  const tellingen = schoneTellingen(data?.tellingen);
  if (tellingen) {
    await env.DB.prepare(
      `INSERT INTO gebruik_tel (dag, apparaat, regio, tellingen) VALUES (?1, ?2, ?3, ?4)
       ON CONFLICT(dag, apparaat, regio) DO UPDATE SET tellingen = excluded.tellingen`,
    ).bind(nederlandseDag(), sleutel, regio, JSON.stringify(tellingen)).run();
    return antwoord(null, 204);
  }
  await env.DB.prepare(
    `INSERT INTO gebruik (dag, apparaat, regio, tv) VALUES (?1, ?2, ?3, ?4)
     ON CONFLICT(dag, apparaat) DO NOTHING`,
  ).bind(nederlandseDag(), sleutel, regio, data?.tv ? 1 : 0).run();
  return antwoord(null, 204);
}

/**
 * Wat er gebruikt wordt, per regio en voor alle regio's samen, over de laatste 7 en 30 dagen.
 * Per telling: hoeveel verschillende apparaten hem hadden en hoe vaak in totaal. Daarnaast hoe
 * vaak een apparaat op een dag terugkwam (uit de tellingen 'bezoek:...'). Dit leest één rij per
 * apparaat per dag per regio; het antwoord wordt bewaard tot de volgende ronde.
 */
async function gebruikscijfers(env) {
  const rijen = await env.DB.prepare(
    'SELECT dag, apparaat, regio, tellingen FROM gebruik_tel WHERE dag >= ?1',
  ).bind(dagTerug(29)).all();
  const weekGrens = dagTerug(6);
  const leeg = () => ({ apparaten: new Set(), per: new Map(), bezoekdagen: { een: 0, paar: 0, veel: 0 } });
  const vensters = { 7: new Map(), 30: new Map() };
  const tel = (venster, regio, rij, tellingen) => {
    for (const naam of [regio, 'alle']) {
      let v = vensters[venster].get(naam);
      if (!v) { v = leeg(); vensters[venster].set(naam, v); }
      v.apparaten.add(rij.apparaat);
      let bezoeken = 0;
      for (const [wat, keer] of Object.entries(tellingen)) {
        let t = v.per.get(wat);
        if (!t) { t = { apparaten: new Set(), keer: 0 }; v.per.set(wat, t); }
        t.apparaten.add(rij.apparaat);
        t.keer += keer;
        if (wat.startsWith('bezoek:')) bezoeken += keer;
      }
      // Een apparaat-dag: hoe vaak kwam dit apparaat die dag in deze regio langs
      if (bezoeken === 1) v.bezoekdagen.een += 1;
      else if (bezoeken >= 2 && bezoeken <= 5) v.bezoekdagen.paar += 1;
      else if (bezoeken > 5) v.bezoekdagen.veel += 1;
    }
  };
  let eerste = null;
  for (const rij of rijen.results) {
    const tellingen = schoneTellingen((() => { try { return JSON.parse(rij.tellingen); } catch { return null; } })());
    if (!tellingen) continue;
    if (!eerste || rij.dag < eerste) eerste = rij.dag;
    tel(30, rij.regio, rij, tellingen);
    if (rij.dag >= weekGrens) tel(7, rij.regio, rij, tellingen);
  }
  const plat = (venster) => Object.fromEntries([...vensters[venster]].map(([naam, v]) => [naam, {
    apparaten: v.apparaten.size,
    bezoekdagen: v.bezoekdagen,
    tellingen: Object.fromEntries([...v.per].sort((a, b) => a[0].localeCompare(b[0]))
      .map(([wat, t]) => [wat, { apparaten: t.apparaten.size, keer: t.keer }])),
  }]));
  return { berekend: isoZonderMillis(new Date()), eerste_dag: eerste, week: plat(7), maand: plat(30) };
}

/* ───────────────────────── schrijven ───────────────────────── */

/* Een lijst die niet veranderd is.
 *
 * Vier op de tien lijsten zijn gelijk aan de vorige meting. Zo'n meting komt niet nog eens in
 * `posities` (drie geschreven rijen per verhaal, met de indexen), maar als één rij in `gelijk`: op
 * dit tijdstip was de lijst dezelfde als op tijdstip `van`. `van` wijst altijd naar een meting die
 * wel in `posities` staat. Er gaat dus niets verloren: elke meting is terug te lezen, ook dat er
 * gekeken is en er niets veranderd was. Lees daarom nooit alleen `posities`:
 *   METINGEN    alle plekken van de bronnen die aan `waar` voldoen, van beide soorten
 *   METINGEN_KORT, VERHALEN_IN  goedkoper, voor wie niet elke meting nodig heeft
 *   STAAT_ONDER onder welk tijdstip de plekken van een meting in `posities` staan
 *
 * Na ANKER_UREN wordt een lijst toch weer helemaal geschreven. Het opschonen bewaart `posities`
 * zoveel langer dan `gelijk`, zodat `van` altijd ergens naar wijst.
 */
const ANKER_UREN = 72;
// Zo oud mag laatste_gezien van een artikel uit een lijst worden voordat hij opnieuw geschreven wordt
const ARTIKEL_VERS_UREN = 20;

const METINGEN = (waar) => `(
  SELECT s.site_id, s.naam, s.soort, s.ritme, s.laatste_tijdstip, p.tijdstip, p.positie, p.artikel_id
  FROM sites s CROSS JOIN posities p ON p.site_id = s.site_id
  WHERE ${waar('p')}
  UNION ALL
  SELECT s.site_id, s.naam, s.soort, s.ritme, s.laatste_tijdstip, g.tijdstip, p.positie, p.artikel_id
  FROM sites s CROSS JOIN gelijk g ON g.site_id = s.site_id
  CROSS JOIN posities p ON p.site_id = g.site_id AND p.tijdstip = g.van
  WHERE ${waar('g')})`;

/**
 * Hetzelfde, maar zonder de metingen waar niets nieuws in staat: van een reeks gelijke lijsten achter
 * elkaar alleen de eerste en de laatste in het venster. Genoeg voor wie wil weten wat er stond, op welke
 * hoogste plek, en wanneer voor het eerst en het laatst. Niet voor wie metingen telt. Een bron die elk uur
 * gemeten wordt heeft vooral gelijke lijsten, en METINGEN leest die allemaal opnieuw.
 *   waar   voorwaarden op de bron (s.)
 *   vanaf  het begin van het venster, bijvoorbeeld '>= ?2'
 */
const METINGEN_KORT = (waar, vanaf) => `(
  SELECT s.site_id, s.naam, s.soort, s.ritme, s.laatste_tijdstip, p.tijdstip, p.positie, p.artikel_id
  FROM sites s CROSS JOIN posities p ON p.site_id = s.site_id
  WHERE ${waar} AND p.tijdstip ${vanaf}
  UNION ALL
  SELECT s.site_id, s.naam, s.soort, s.ritme, s.laatste_tijdstip, g.tijdstip, p.positie, p.artikel_id
  FROM sites s CROSS JOIN gelijk g ON g.site_id = s.site_id
  CROSS JOIN posities p ON p.site_id = g.site_id AND p.tijdstip = g.van
  WHERE ${waar} AND g.tijdstip ${vanaf} AND (
    (SELECT n.van FROM gelijk n WHERE n.site_id = g.site_id AND n.tijdstip > g.tijdstip
     ORDER BY n.tijdstip LIMIT 1) IS NOT g.van
    OR (SELECT v.van FROM gelijk v WHERE v.site_id = g.site_id AND v.tijdstip < g.tijdstip AND v.tijdstip ${vanaf}
        ORDER BY v.tijdstip DESC LIMIT 1) IS NOT g.van))`;

/**
 * Alleen welke verhalen er in het venster in een lijst stonden (artikel_id, soms dubbel). Een lijst uit
 * `gelijk` verwijst naar een meting die zelf in het venster ligt, behalve hooguit bij de eerste: dus is
 * die ene genoeg.
 */
const VERHALEN_IN = (waar, vanaf) => `
  SELECT p.artikel_id
  FROM sites s CROSS JOIN posities p ON p.site_id = s.site_id
  WHERE ${waar} AND p.tijdstip ${vanaf}
  UNION ALL
  SELECT p.artikel_id
  FROM sites s CROSS JOIN posities p ON p.site_id = s.site_id AND p.tijdstip = (
    SELECT g.van FROM gelijk g WHERE g.site_id = s.site_id AND g.tijdstip ${vanaf} ORDER BY g.tijdstip LIMIT 1)
  WHERE ${waar}`;

const STAAT_ONDER = (siteId, tijdstip) =>
  `COALESCE((SELECT g.van FROM gelijk g WHERE g.site_id = ${siteId} AND g.tijdstip = ${tijdstip}), ${tijdstip})`;

const eerder = (ronde, uren) => isoZonderMillis(new Date(Date.parse(ronde) - uren * 3600000));

/** Het tijdstip van de meting waar deze lijst precies gelijk aan is, of null. De laatste meting in
 * `posities` is altijd de laatste die anders was, dus daarmee vergelijken is genoeg. */
async function gelijkAan(env, siteId, ronde, rijen) {
  const { results } = await env.DB.prepare(
    `SELECT p.tijdstip, p.positie, a.sleutel
     FROM posities p JOIN artikelen a ON a.id = p.artikel_id
     WHERE p.site_id = ?1 AND p.tijdstip = (
       SELECT MAX(tijdstip) FROM posities WHERE site_id = ?1 AND tijdstip < ?2)`,
  ).bind(siteId, ronde).all();
  if (results.length !== rijen.length || results[0].tijdstip < eerder(ronde, ANKER_UREN)) return null;
  const vorige = new Map(results.map((r) => [r.positie, r.sleutel]));
  return rijen.every((r) => vorige.get(r.positie) === r.sleutel) ? results[0].tijdstip : null;
}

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
  const van = gelukt ? await gelijkAan(env, siteId, ronde, rijen) : null;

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
           laatste_gezien = MAX(excluded.laatste_gezien, artikelen.laatste_gezien)
         WHERE excluded.url != artikelen.url OR excluded.titel != artikelen.titel
            OR excluded.premium != artikelen.premium
            OR (excluded.publicatie_tijd IS NOT NULL
                AND excluded.publicatie_tijd IS NOT artikelen.publicatie_tijd)
            OR (excluded.sectie IS NOT NULL AND excluded.sectie IS NOT artikelen.sectie)
            OR artikelen.laatste_gezien < ?4`,
      ).bind(lijst, siteId, ronde, eerder(ronde, ARTIKEL_VERS_UREN)),
      van ? db.prepare(
        'INSERT OR IGNORE INTO gelijk (site_id, tijdstip, van) VALUES (?1, ?2, ?3)',
      ).bind(siteId, ronde, van) : db.prepare(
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

  await zetMeta(env, 'database_bytes', uitkomst.meta?.size_after ?? null);
  // `eigen` ontbreekt als deze ronde onze eigen artikelen niet las (JL_ZONDER_MISSEN)
  if (data.eigen === true) {
    try { await volgEigen(env, ronde, data.snel_uit === true); } catch (e) { console.error('Eigen artikelen volgen mislukt:', e); }
  }
  // Wat deze ronde las en schreef: wat de scraper optelde uit de koppen van de antwoorden, plus
  // dit afronden zelf (en twee rijen voor het bijschrijven van de telling)
  const gelezen = Math.round(getal(data.rijen_gelezen)) + (env.teller?.gelezen ?? 0);
  const geschreven = Math.round(getal(data.rijen_geschreven)) + (env.teller?.n ?? 0) + 2;
  try {
    await telDag(env, 'scraper', gelezen, geschreven, 1);
  } catch (e) {
    console.error('Telling van de rijen mislukt:', e);     // de ronde zelf is wel af
  }
  const cacheGeleegd = await leegCache(ctx);
  return antwoord({ ok: true, ronde, cache_geleegd: cacheGeleegd,
    rijen_gelezen: gelezen, rijen_geschreven: geschreven });
}

/**
 * Voor het alarm, aan het eind van elke ronde: kwam er van elke eigen site iets binnen, en wanneer
 * was dat voor het laatst iets nieuws? ontvangEigen schrijft het eerste artikel van een site elke ronde
 * opnieuw, dus een site zonder rij van deze ronde gaf niets.
 */
async function volgEigen(env, ronde, snelUit) {
  const regios = [...REGIOS];
  const [vorig, gezien] = await Promise.all([
    leesMeta(env, 'eigenstand'),
    // Een halve dag terug is genoeg: wat ouder is staat al in de vorige stand
    env.DB.prepare(
      `SELECT site_id, MAX(laatste_gezien) AS gezien, MAX(eerste_gezien) AS nieuw FROM eigen_artikelen
       WHERE regio IN (${regios.map((_, i) => `?${i + 2}`).join(', ')}) AND laatste_gezien >= ?1
       GROUP BY site_id`,
    ).bind(eerder(ronde, 12), ...regios).all(),
  ]);
  if (vorig?.ronde >= ronde) return;       // een ronde die nog eens wordt afgerond telt niet dubbel
  const nu = new Map(gezien.results.map((r) => [r.site_id, r]));
  const sites = {};
  for (const s of REGIO_LIJST.flatMap((r) => r.eigen)) {
    const was = vorig?.sites?.[s.site_id];
    const r = nu.get(s.site_id);
    sites[s.site_id] = {
      naam: s.naam,
      mis: r?.gezien >= ronde ? 0 : (was?.mis ?? 0) + 1,
      // Nog nooit iets gezien: tellen vanaf de eerste ronde die dit bijhoudt
      nieuw: [r?.nieuw, was?.nieuw].filter(Boolean).sort().pop() ?? ronde,
    };
  }
  await zetMeta(env, 'eigenstand', { ronde, sites, snel_uit: snelUit });
}

/* ───────────────────────── wat wij missen: eigen artikelen en koppelingen ───────────────────────── */

const INTRO_MAX = 320;                 // tekens van de intro die bewaard worden
// Zo oud mag laatste_gezien van een eigen artikel worden voordat hij opnieuw geschreven wordt.
// Iets minder dan een dag: elk artikel dat er nog staat wordt dan één keer per dag bijgewerkt.
const EIGEN_VERS_UREN = 20;
const ZONDER_INTRO_MAX = 30;           // hooguit zoveel adressen terug om de intro van op te halen
const ZONDER_INTRO_DAGEN = 5;          // zo oud mag een artikel zijn dat niet meer in de feed staat
// Met welke versie van de lezer (eigen.py) een artikelpagina gelezen is. Leest die voortaan meer, hoog
// dit dan op: pagina's waar niets op te vinden was worden dan nog één keer gelezen. Versie 2
// (29 december 2026) kent ook het begin van de tekst zelf: AT5 heeft geen beschrijving in de pagina.
const PAGINA_LEZER = 2;

/** Alle artikelen die de scraper op een eigen site zag staan (niet alleen de meest gelezen).
 *
 * Per artikel mag de scraper de intro en de trefwoorden meesturen (uit de feed van de omroep).
 * Die gaan naar eigen_tekst en worden alleen geschreven als ze nieuw of anders zijn. Het antwoord
 * noemt in `zonder_intro` de artikelen van deze ronde waar nog niets van bekend is: daarvan haalt
 * de scraper de intro van de artikelpagina en stuurt die na met `alleen_tekst: true`. Dan wordt
 * alleen eigen_tekst bijgewerkt; een lege intro telt dan als "geprobeerd, stond er niet". */
async function ontvangEigen(env, data) {
  const ronde = data.ronde;
  if (typeof ronde !== 'string' || !RONDE_PATROON.test(ronde)) {
    return fout(400, 'ronde ontbreekt of heeft niet de vorm 2026-12-09T14:17:00Z.');
  }
  const siteId = tekst(data.site_id, 80);
  const regio = tekst(data.regio, 20);
  if (!siteId || !/^[a-z0-9_]+$/.test(siteId)) return fout(400, 'site_id ontbreekt.');
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const alleenTekst = data.alleen_tekst === true;

  const rijen = [];
  const teksten = [];
  const gezien = new Set();
  for (const a of Array.isArray(data.artikelen) ? data.artikelen.slice(0, 400) : []) {
    const url = tekst(a?.url, 1000);
    const titel = tekst(a?.titel, 500);
    if (!url || !/^https?:\/\//i.test(url) || (!titel && !alleenTekst)) continue;
    const sleutel = `${siteId}|${tekst(a.publisher_id, 200) || url}`;
    if (gezien.has(sleutel)) continue;
    gezien.add(sleutel);
    const publicatie = tekst(a.publicatie_tijd, 40);
    rijen.push({
      sleutel, url, titel, sectie: tekst(a.sectie, 80),
      publicatie_tijd: publicatie && RONDE_PATROON.test(publicatie) ? publicatie : null,
    });
    const intro = tekst(a.intro, INTRO_MAX) ?? '';
    const trefwoorden = (Array.isArray(a.trefwoorden) ? a.trefwoorden : [])
      .map((t) => tekst(t, 60)).filter(Boolean).slice(0, 12).join(' | ').slice(0, 400);
    // Zonder intro en zonder trefwoorden valt er niets te bewaren, behalve als de scraper de
    // artikelpagina net gelezen heeft: dan onthouden we dat er niets stond.
    if (intro || trefwoorden || alleenTekst) teksten.push({ sleutel, intro, trefwoorden });
  }
  if (rijen.length === 0) return antwoord({ ok: true, site_id: siteId, opgeslagen: 0, zonder_intro: [] });

  const opdrachten = [];
  if (!alleenTekst) {
    // Een artikel dat er al staat wordt alleen geschreven als er iets aan veranderd is, of als
    // laatste_gezien ouder is dan EIGEN_VERS_UREN: elke geschreven rij telt mee voor de daggrens
    // van de database, met een extra rij voor de index. Het eerste artikel van de lijst gaat
    // altijd mee. Zo klopt MAX(laatste_gezien) per site nog steeds op de ronde nauwkeurig.
    opdrachten.push(env.DB.prepare(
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
         laatste_gezien = MAX(excluded.laatste_gezien, eigen_artikelen.laatste_gezien)
       WHERE excluded.url != eigen_artikelen.url
          OR excluded.titel != eigen_artikelen.titel
          OR (excluded.sectie IS NOT NULL AND excluded.sectie IS NOT eigen_artikelen.sectie)
          OR (excluded.publicatie_tijd IS NOT NULL
              AND excluded.publicatie_tijd IS NOT eigen_artikelen.publicatie_tijd)
          OR eigen_artikelen.laatste_gezien < ?5
          OR excluded.sleutel = ?6`,
    ).bind(JSON.stringify(rijen), siteId, regio, ronde,
      eerder(ronde, EIGEN_VERS_UREN), rijen[0].sleutel));
  }
  if (teksten.length > 0) {
    // Alleen schrijven wat nieuw of anders is: de feed stuurt elke ronde dezelfde vijftig
    // artikelen, en elke geschreven rij telt mee voor de daggrens van de database. Een lege
    // waarde overschrijft nooit iets wat er al staat. ?3 is PAGINA_LEZER als de scraper de artikelpagina
    // gelezen heeft: dat onthouden we, ook als er niets bruikbaars op stond.
    opdrachten.push(env.DB.prepare(
      `INSERT INTO eigen_tekst (sleutel, intro, trefwoorden, pagina_gelezen, bijgewerkt)
       SELECT json_extract(j.value, '$.sleutel'), json_extract(j.value, '$.intro'),
              json_extract(j.value, '$.trefwoorden'), ?3, ?2
       FROM json_each(?1) AS j
       WHERE true
       ON CONFLICT(sleutel) DO UPDATE SET
         intro = CASE WHEN excluded.intro != '' THEN excluded.intro ELSE eigen_tekst.intro END,
         trefwoorden = CASE WHEN excluded.trefwoorden != '' THEN excluded.trefwoorden ELSE eigen_tekst.trefwoorden END,
         pagina_gelezen = MAX(excluded.pagina_gelezen, eigen_tekst.pagina_gelezen),
         bijgewerkt = excluded.bijgewerkt
       WHERE (excluded.intro != '' AND excluded.intro != eigen_tekst.intro)
          OR (excluded.trefwoorden != '' AND excluded.trefwoorden != eigen_tekst.trefwoorden)
          OR excluded.pagina_gelezen > eigen_tekst.pagina_gelezen`,
    ).bind(JSON.stringify(teksten), ronde, alleenTekst ? PAGINA_LEZER : 0));
  }
  if (opdrachten.length > 0) await env.DB.batch(opdrachten);
  if (alleenTekst) return antwoord({ ok: true, site_id: siteId, opgeslagen: teksten.length, zonder_intro: [] });

  // Welke artikelen hebben nog geen intro, en is hun pagina ook nog niet gelezen? Die van deze ronde,
  // en wat pas uit de feed verdween: dat vergelijken we nog dagen. De nieuwste eerst: die staan nu in
  // de lijsten van de concurrenten. snel.py (met `nummers`) kijkt alleen naar wat hij zelf stuurde.
  const zonder = await env.DB.prepare(
    `SELECT e.url, e.titel, substr(e.sleutel, ?3) AS publisher_id
     FROM eigen_artikelen e LEFT JOIN eigen_tekst t ON t.sleutel = e.sleutel
     WHERE e.site_id = ?1 AND (e.sleutel IN (SELECT value FROM json_each(?2))
         OR e.id IN (SELECT id FROM eigen_artikelen WHERE regio = ?4 AND laatste_gezien >= ?5))
       AND (t.sleutel IS NULL OR (t.intro = '' AND t.pagina_gelezen < ${PAGINA_LEZER}))
     ORDER BY COALESCE(e.publicatie_tijd, e.eerste_gezien) DESC LIMIT ${ZONDER_INTRO_MAX}`,
  ).bind(siteId, JSON.stringify(rijen.map((r) => r.sleutel)), siteId.length + 2, regio,
    data.nummers === true ? '9999' : dagenGeleden(ZONDER_INTRO_DAGEN)).all();
  // snel.py wil weten welk nummer onze nieuwe artikelen kregen
  const nummers = data.nummers !== true ? undefined : (await env.DB.prepare(
    'SELECT id, url FROM eigen_artikelen WHERE sleutel IN (SELECT value FROM json_each(?1))',
  ).bind(JSON.stringify(rijen.map((r) => r.sleutel))).all()).results;
  return antwoord({ ok: true, site_id: siteId, opgeslagen: rijen.length, zonder_intro: zonder.results, nummers });
}

/** Wat de koppelaar nodig heeft: recente verhalen van concurrenten en onze eigen artikelen. */
async function koppelstof(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const db = env.DB;
  const verhalen = (welke) =>
      `SELECT a.id, a.titel, a.url, a.sectie, a.uitgever, a.eerste_gezien,
              k.eigen_id AS vorige_eigen_id, k.oordeel AS vorig_oordeel, k.score AS vorige_score,
              m.oordeel AS model_oordeel, m.eigen_id AS model_eigen_id, m.gezien AS model_gezien,
              m.bijgewerkt AS model_bijgewerkt,
              (SELECT json_group_object(r.eigen_id, r.antwoord) FROM redactieoordelen r
               WHERE r.regio = ?1 AND r.artikel_id = a.id) AS redactie
       FROM artikelen a
       LEFT JOIN oordelen k ON k.artikel_id = a.id AND k.regio = ?1
       LEFT JOIN modeloordelen m ON m.artikel_id = a.id AND m.regio = ?1
       WHERE a.id IN (
         ${VERHALEN_IN(`s.regio = ?1 AND ${welke}`, '>= ?2')})
       LIMIT 3000`;
  const [concurrent, eigen, neven] = await db.batch([
    db.prepare(verhalen(`s.soort NOT IN ${GEEN_CONCURRENT}`)).bind(regio, urenGeleden(KOPPEL_UREN)),
    // De intro en de trefwoorden gaan mee: de koppelaar gebruikt ze als extra bewijs. `intro_op` is er
    // alleen als de intro van de artikelpagina komt: het taalmodel zag het artikel dan soms eerst zonder
    db.prepare(
      `SELECT e.id, e.site_id, e.titel, e.url, e.sectie, e.publicatie_tijd, e.eerste_gezien, t.intro, t.trefwoorden,
              CASE WHEN t.intro != '' AND t.pagina_gelezen = ${PAGINA_LEZER} THEN t.bijgewerkt END AS intro_op
       FROM eigen_artikelen e LEFT JOIN eigen_tekst t ON t.sleutel = e.sleutel
       WHERE e.regio = ?1 AND e.laatste_gezien >= ?2
       ORDER BY e.laatste_gezien DESC LIMIT 6000`,
    ).bind(regio, dagenGeleden(EIGEN_DAGEN)),
    db.prepare(verhalen('s.site_id IN (SELECT value FROM json_each(?3))'))
      .bind(regio, urenGeleden(KOPPEL_UREN), nevensites(regio)),
  ]);
  return antwoord({
    regio, concurrent: concurrent.results.map(metAfgewezen), eigen: eigen.results,
    // Verhalen in de lijst van een nevensite, en welke sites dat zijn: die worden alleen met de
    // artikelen van de hoofdsite vergeleken
    neven: neven.results.map(metAfgewezen), nevensites: JSON.parse(nevensites(regio)),
  });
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
    await env.DB.prepare(
      `INSERT INTO oordelen (artikel_id, regio, eigen_id, score, oordeel, bijgewerkt)
       SELECT json_extract(j.value, '$.artikel_id'), ?3, json_extract(j.value, '$.eigen_id'),
              json_extract(j.value, '$.score'), json_extract(j.value, '$.oordeel'), ?2
       FROM json_each(?1) AS j
       WHERE true
       ON CONFLICT(artikel_id, regio) DO UPDATE SET
         eigen_id = excluded.eigen_id, score = excluded.score, oordeel = excluded.oordeel,
         bijgewerkt = excluded.bijgewerkt`,
    ).bind(JSON.stringify(rijen), nu, regio).run();
  }
  await zetMeta(env, `gekoppeld_${regio}`, nu);
  return antwoord({ ok: true, opgeslagen: rijen.length });
}

/* ───────────────────────── het taalmodel ─────────────────────────
 *
 * Na elke ronde kijkt een taalmodel of een kop van een concurrent en een artikel van ons over
 * dezelfde gebeurtenis gaan (taalmodel.py). Het model draait op de machine van GitHub Actions; de
 * Worker bewaart alleen de oordelen.
 */

const MODEL_DELEN = 20;

/** Bewaart wat één machine aan het model moet voorleggen, als één rij. Anders zou elke machine zelf de
 * lijsten van alle regio's lezen, en dat kost per keer tienduizenden gelezen rijen. */
async function bewaarModelwerk(env, data) {
  const deel = Number(data.deel);
  if (!Number.isInteger(deel) || deel < 0 || deel >= MODEL_DELEN || !Array.isArray(data.werk)) {
    return fout(400, 'deel of werk klopt niet.');
  }
  await zetMeta(env, `modelwerk_${deel}`, data.werk);
  const gelezen = Number(data.rijen_gelezen);
  if (gelezen > 0) await telDag(env, 'taalmodel', Math.round(gelezen), 1);
  return antwoord({ ok: true });
}

/** Bewaart oordelen van het taalmodel. Alles wordt nagelopen: het komt van buiten. */
async function ontvangModeloordelen(env, data) {
  const regio = tekst(data.regio, 20);
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const heel = (v) => { const n = Number.parseInt(v, 10); return Number.isInteger(n) && n > 0 ? n : null; };
  const rijen = [];
  for (const o of Array.isArray(data.oordelen) ? data.oordelen.slice(0, 200) : []) {
    const artikelId = heel(o?.artikel_id);
    const eigenId = heel(o?.eigen_id);
    if (!artikelId || !OORDELEN.has(o.oordeel) || (o.oordeel !== 'gemist' && !eigenId)) continue;
    rijen.push({
      artikel_id: artikelId,
      eigen_id: o.oordeel === 'gemist' ? null : eigenId,
      oordeel: o.oordeel,
      gezien: JSON.stringify([...new Set((Array.isArray(o.gezien) ? o.gezien : []).map(heel).filter(Boolean))].slice(-200)),
    });
  }
  if (rijen.length > 0) {
    await env.DB.prepare(
      `INSERT INTO modeloordelen (artikel_id, regio, eigen_id, oordeel, gezien, bijgewerkt)
       SELECT json_extract(j.value, '$.artikel_id'), ?2, json_extract(j.value, '$.eigen_id'),
              json_extract(j.value, '$.oordeel'), json_extract(j.value, '$.gezien'), ?3
       FROM json_each(?1) AS j
       WHERE true
       ON CONFLICT(artikel_id, regio) DO UPDATE SET
         eigen_id = excluded.eigen_id, oordeel = excluded.oordeel, gezien = excluded.gezien,
         bijgewerkt = excluded.bijgewerkt
       -- Vond het model tussen twee rondes al dat wij het hebben, dan wint dat van een machine die
       -- hetzelfde verhaal nog zonder ons nieuwste artikel bekeek
       WHERE modeloordelen.oordeel != 'gehad' OR excluded.oordeel = 'gehad'`,
    ).bind(JSON.stringify(rijen), regio, isoZonderMillis(new Date())).run();
  }
  return antwoord({ ok: true, opgeslagen: rijen.length });
}

/** De nieuwste verhalen die nog geen onderwerp kregen, van alle regio's samen (onderwerp.py). Zoekt op
    nummer: die lopen op, en zo hoeft niet de hele tabel gelezen te worden. */
async function onderwerpstof(env) {
  const rijen = await env.DB.prepare(
    `SELECT a.id, a.titel, a.url, a.sectie, a.uitgever
     FROM artikelen a LEFT JOIN onderwerplabels l ON l.artikel_id = a.id
     WHERE a.id > (SELECT MAX(id) FROM artikelen) - ${LABEL_VENSTER} AND l.artikel_id IS NULL
     ORDER BY a.id DESC`,
  ).all();
  return antwoord({ verhalen: rijen.results });
}

async function ontvangOnderwerplabels(env, data) {
  const rijen = [];
  for (const l of Array.isArray(data.labels) ? data.labels.slice(0, LABEL_VENSTER) : []) {
    const id = Number(l?.artikel_id);
    if (!Number.isInteger(id) || id < 1 || (l.onderwerp !== '' && !ONDERWERPLABELS.has(l.onderwerp))) continue;
    rijen.push({ id, onderwerp: l.onderwerp });
  }
  if (rijen.length > 0) {
    await env.DB.prepare(
      `INSERT INTO onderwerplabels (artikel_id, onderwerp)
       SELECT json_extract(j.value, '$.id'), json_extract(j.value, '$.onderwerp') FROM json_each(?1) AS j
       WHERE true
       ON CONFLICT(artikel_id) DO UPDATE SET onderwerp = excluded.onderwerp
       WHERE onderwerplabels.onderwerp != excluded.onderwerp`,
    ).bind(JSON.stringify(rijen)).run();
  }
  return antwoord({ ok: true, opgeslagen: rijen.length });
}

/* ───────────────────────── twijfelgevallen: wat de redactie ervan vindt ─────────────────────────
 *
 * Een redacteur zegt van een verhaal van een concurrent en een artikel van ons of het hetzelfde
 * nieuws is. Dat antwoord gaat boven koppelen.py en boven het taalmodel. Het staat meteen op de site:
 * de Worker legt het over de bewaarde lijsten heen (metRedactie), zonder de cache te legen. Bij de
 * volgende ronde rekent de scraper ermee verder. De koppen gaan mee, zodat de paren als voorbeeld en
 * als meting blijven dienen als de artikelen zelf zijn opgeruimd (taalmodel.py, `leer`).
 */

/** Een artikel van ons bij een geplakt adres. Vergelijkt op site en pad: zonder www, ? en #. */
async function eigenBijAdres(env, regio, adres) {
  const delen = (ruw) => {
    try {
      const u = new URL(ruw);
      return { site: u.hostname.replace(/^www\./, ''), pad: u.pathname.replace(/\/+$/, '') };
    } catch { return null; }
  };
  const zoek = delen(alleenWeb(adres));
  if (!zoek || zoek.pad.length < 2) return null;
  const rijen = await env.DB.prepare(
    `SELECT id, url FROM eigen_artikelen WHERE regio = ?1 AND instr(url, ?2) > 0
     ORDER BY laatste_gezien DESC LIMIT 20`,
  ).bind(regio, zoek.pad).all();
  return rijen.results.find((r) => {
    const d = delen(r.url);
    return d && d.site === zoek.site && d.pad === zoek.pad;
  })?.id ?? null;
}

/** Bewaart één antwoord; zonder `antwoord` wordt het weggehaald. Geeft de nieuwe stand terug. */
async function bewaarOordeel(env, wie, regio, data) {
  const heel = (v) => { const n = Number(v); return Number.isInteger(n) && n > 0 ? n : null; };
  const artikelId = heel(data.artikel_id);
  const weg = data.antwoord === null;
  if (!artikelId || (!weg && !ANTWOORDEN.has(data.antwoord))) return fout(400, 'Er ontbreekt een verhaal of een antwoord.');
  const eigenId = heel(data.eigen_id) ?? await eigenBijAdres(env, regio, data.eigen_url);
  if (!eigenId) {
    return fout(404, 'Dit adres staat niet bij onze artikelen van de laatste weken. Plak de link van het artikel op onze eigen site.');
  }
  const db = env.DB;
  if (weg) {
    await db.prepare('DELETE FROM redactieoordelen WHERE regio = ?1 AND artikel_id = ?2 AND eigen_id = ?3')
      .bind(regio, artikelId, eigenId).run();
    return antwoord(await redactieStand(env, wie));
  }
  // Wat de site en het model van dit paar vonden gaat mee: zo is te zien waar ze ernaast zaten. Bij
  // een tweede antwoord op hetzelfde paar blijft dat staan, want dan weet de site het al.
  const uit = await db.prepare(
    `INSERT INTO redactieoordelen
       (regio, artikel_id, eigen_id, antwoord, titel, eigen_titel, eigen_intro, was, model, rol, bijgewerkt)
     SELECT ?1, a.id, e.id, ?4, a.titel, e.titel, COALESCE(t.intro, ''),
            CASE WHEN k.eigen_id = e.id THEN k.oordeel ELSE 'gemist' END,
            CASE WHEN m.eigen_id = e.id THEN m.oordeel
                 WHEN EXISTS (SELECT 1 FROM json_each(m.gezien) g WHERE g.value = e.id) THEN 'gemist' END,
            ?5, ?6
     FROM artikelen a
     JOIN eigen_artikelen e ON e.id = ?3 AND e.regio = ?1
     LEFT JOIN eigen_tekst t ON t.sleutel = e.sleutel
     LEFT JOIN oordelen k ON k.artikel_id = a.id AND k.regio = ?1
     LEFT JOIN modeloordelen m ON m.artikel_id = a.id AND m.regio = ?1
     WHERE a.id = ?2
     ON CONFLICT(regio, artikel_id, eigen_id) DO UPDATE SET
       antwoord = excluded.antwoord, rol = excluded.rol, bijgewerkt = excluded.bijgewerkt`,
  ).bind(regio, artikelId, eigenId, data.antwoord, wie.rol, isoZonderMillis(new Date())).run();
  if (!uit.meta?.changes) return fout(404, 'Dit verhaal is niet meer bewaard.');
  if (data.antwoord === 'zelfde') {
    // Er hoort één artikel van ons bij een verhaal: het laatste antwoord geldt
    await db.prepare(
      `DELETE FROM redactieoordelen
       WHERE regio = ?1 AND artikel_id = ?2 AND eigen_id != ?3 AND antwoord = 'zelfde'`,
    ).bind(regio, artikelId, eigenId).run();
  }
  return antwoord(await redactieStand(env, wie));
}

/** Welke paren al een antwoord hebben, van alle omroepen: 'regio|verhaal|artikel van ons'. */
async function alBeoordeeld(env) {
  const rijen = await env.DB.prepare(
    'SELECT regio, artikel_id, eigen_id FROM redactieoordelen WHERE bijgewerkt >= ?1',
  ).bind(dagenGeleden(REDACTIE_DAGEN)).all();
  return new Set(rijen.results.map((r) => `${r.regio}|${r.artikel_id}|${r.eigen_id}`));
}

/** Alle twijfelgevallen van alle omroepen, het nieuwste eerst. laatste_gezien van een artikel kan
    ARTIKEL_VERS_UREN achterlopen, dus er staat soms een verhaal bij dat net uit de lijsten is. */
async function twijfel(env) {
  const rijen = await env.DB.prepare(
    `SELECT k.regio, a.id, a.titel, a.url, a.sectie, a.uitgever, a.eerste_gezien, a.site_id, s.naam AS bron,
            e.id AS eigen_id, e.titel AS eigen_titel, e.url AS eigen_url, e.site_id AS eigen_site,
            COALESCE(e.publicatie_tijd, e.eerste_gezien) AS eigen_tijd, substr(t.intro, 1, 400) AS eigen_intro
     FROM oordelen k
     JOIN artikelen a ON a.id = k.artikel_id
     JOIN eigen_artikelen e ON e.id = k.eigen_id
     LEFT JOIN eigen_tekst t ON t.sleutel = e.sleutel
     LEFT JOIN sites s ON s.site_id = a.site_id
     WHERE k.oordeel = 'twijfel' AND k.bijgewerkt >= ?1 AND a.laatste_gezien >= ?2
     ORDER BY a.eerste_gezien DESC, a.id DESC LIMIT 1000`,
  ).bind(dagenGeleden(REDACTIE_DAGEN), urenGeleden(MISSEN_UREN + ARTIKEL_VERS_UREN)).all();
  const neven = new Set([...REGIOS].flatMap((r) => JSON.parse(nevensites(r))));
  return json({
    paren: rijen.results.map((v) => ({
      regio: v.regio, id: v.id, titel: v.titel, url: v.url, sectie: v.sectie, uitgever: v.uitgever,
      eerste_gezien: v.eerste_gezien, bron: v.bron, tweede: neven.has(v.site_id),
      eigen: { id: v.eigen_id, titel: v.eigen_titel, url: v.eigen_url, site_id: v.eigen_site, tijd: v.eigen_tijd, intro: v.eigen_intro },
    })),
  }, 200, CACHE_KOPPEN);
}

/** Hoeveel er beoordeeld is, de laatste twintig, en wat de laatste meting met voorbeelden opleverde. Van
    alle omroepen samen; met het wachtwoord van een omroep alleen van die omroep. */
async function redactieStand(env, wie) {
  const regio = wie.rol === 'omroep' ? wie.regio : null;
  const [telling, laatste, alle] = await env.DB.batch([
    env.DB.prepare('SELECT antwoord, COUNT(*) AS n FROM redactieoordelen WHERE ?1 IS NULL OR regio = ?1 GROUP BY antwoord').bind(regio),
    env.DB.prepare(
      `SELECT regio, artikel_id, eigen_id, antwoord, titel, eigen_titel, bijgewerkt
       FROM redactieoordelen WHERE ?1 IS NULL OR regio = ?1 ORDER BY bijgewerkt DESC LIMIT 20`,
    ).bind(regio),
    env.DB.prepare("SELECT COUNT(*) AS n FROM redactieoordelen WHERE antwoord != 'onbekend'"),
  ]);
  const n = Object.fromEntries(telling.results.map((r) => [r.antwoord, r.n]));
  const leren = await leesMeta(env, 'leren');
  return {
    telling: { zelfde: n.zelfde ?? 0, anders: n.anders ?? 0, onbekend: n.onbekend ?? 0 },
    laatste: laatste.results,
    // Van alle omroepen samen: daar leert het model van. De voorbeelden zelf gaan niet mee.
    leren: {
      bruikbaar: alle.results[0]?.n ?? 0,
      gemeten_op: leren?.gemeten_op ?? null, aan: Boolean(leren?.aan), getest: leren?.getest ?? 0,
      zonder: leren?.zonder ?? null, met: leren?.met ?? null,
    },
  };
}

/** De antwoorden van de laatste dagen, om over de lijsten heen te leggen. */
async function recentBeoordeeld(env, regio) {
  const rijen = await env.DB.prepare(
    `SELECT r.artikel_id, r.eigen_id, r.antwoord, e.titel, e.url, e.site_id,
            COALESCE(e.publicatie_tijd, e.eerste_gezien) AS tijd
     FROM redactieoordelen r JOIN eigen_artikelen e ON e.id = r.eigen_id
     WHERE r.regio = ?1 AND r.bijgewerkt >= ?2`,
  ).bind(regio, dagenGeleden(REDACTIE_DAGEN)).all();
  return rijen.results;
}

/** Legt de antwoorden van de redactie over een bewaard antwoord heen. */
function metRedactie(pad, data, rijen) {
  const zelfde = new Map();
  const oordeel = new Map();             // 'verhaal|adres van ons artikel' → antwoord
  for (const r of rijen) {
    if (r.antwoord === 'zelfde') {
      zelfde.set(r.artikel_id, { id: r.eigen_id, titel: r.titel, url: r.url, site_id: r.site_id, tijd: r.tijd });
    } else oordeel.set(`${r.artikel_id}|${r.url}`, r.antwoord);
  }
  // `ids`: de verhalen waar dit over gaat. Bij een onderwerp zijn dat er soms meer.
  const pas = (o, ids) => {
    const ja = ids.map((id) => zelfde.get(id)).find(Boolean);
    if (ja) return { ...o, oordeel: 'gehad', eigen: ja, redactie: 'zelfde' };
    const antwoorden = o.eigen ? ids.map((id) => oordeel.get(`${id}|${o.eigen.url}`)) : [];
    if (antwoorden.includes('anders')) {
      return { ...o, oordeel: 'gemist', eigen: null, redactie: 'anders' };
    }
    return antwoorden.includes('onbekend') ? { ...o, redactie: 'onbekend' } : o;
  };
  if (pad === '/api/missen') {
    const neven = (data.neven ?? []).map((v) => pas(v, [v.id])).filter((v) => v.oordeel !== 'gemist');
    // Een verhaal van de tweede eigen site dat tot nu toe niet gekoppeld was staat nog niet in de lijst
    const bekend = new Set([...neven, ...(data.verhalen ?? [])].map((v) => v.id));
    for (const [id, eigen] of zelfde) {
      if (!bekend.has(id)) neven.push({ id, oordeel: 'gehad', eigen, redactie: 'zelfde' });
    }
    return { ...data, verhalen: (data.verhalen ?? []).map((v) => pas(v, [v.id])), neven };
  }
  const lijst = (rij) => (rij ?? []).map((o) => pas(o, o.ids ?? []));
  return pad === '/api/kansen'
    ? { ...data, kansen: lijst(data.kansen).filter((k) => k.oordeel !== 'gehad') }
    : { ...data, onderwerpen: lijst(data.onderwerpen) };
}

/** Voor de koppelstof: wat de redactie afwees heeft het model al "gezien". Wees de redactie juist het
    artikel af dat het model koos, dan vervalt dat oordeel en kijkt het model opnieuw naar de rest. */
function metAfgewezen(verhaal) {
  let antwoorden = {};
  try { antwoorden = JSON.parse(verhaal.redactie ?? '{}'); } catch { /* geen antwoorden */ }
  const anders = Object.keys(antwoorden).filter((id) => antwoorden[id] === 'anders').map(Number);
  if (anders.length === 0) return verhaal;
  if (anders.includes(verhaal.model_eigen_id)) {
    return { ...verhaal, model_oordeel: null, model_eigen_id: null, model_gezien: JSON.stringify(anders) };
  }
  let gezien = [];
  try { gezien = JSON.parse(verhaal.model_gezien ?? '[]'); } catch { /* blijft leeg */ }
  return { ...verhaal, model_gezien: JSON.stringify([...new Set([...gezien, ...anders])]) };
}

/** Wat taalmodel.py nodig heeft om te leren: de beoordeelde paren, en de stand van de vorige keer. */
async function voorbeelden(env) {
  const rijen = await env.DB.prepare(
    `SELECT regio, artikel_id, eigen_id, antwoord, titel, eigen_titel, eigen_intro, was, bijgewerkt
     FROM redactieoordelen WHERE antwoord != 'onbekend' ORDER BY bijgewerkt DESC LIMIT ${VOORBEELDEN_MAX}`,
  ).all();
  return antwoord({ paren: rijen.results, leren: await leesMeta(env, 'leren') });
}

/** De uitkomst van een meting: helpen de voorbeelden, en zo ja welke gaan er mee met de opdracht? */
async function bewaarLeren(env, data) {
  const getal = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);
  const score = (s) => (s ? { goed: getal(s.goed), fout: getal(s.fout) } : null);
  const paren = (Array.isArray(data.voorbeelden) ? data.voorbeelden : []).slice(0, 12)
    .map((v) => ({
      titel: tekst(v?.titel, 300), eigen_titel: tekst(v?.eigen_titel, 300),
      eigen_intro: tekst(v?.eigen_intro, 400) ?? '', antwoord: v?.antwoord,
    }))
    .filter((v) => v.titel && v.eigen_titel && (v.antwoord === 'zelfde' || v.antwoord === 'anders'));
  await zetMeta(env, 'leren', {
    gemeten_op: isoZonderMillis(new Date()),
    paren: getal(data.paren), getest: getal(data.getest),
    zonder: score(data.zonder), met: score(data.met),
    aan: data.aan === true && paren.length > 0,
    voorbeelden: paren,
  });
  return antwoord({ ok: true });
}

/** Na de laatste vraag: onthouden of het model antwoordde (voor het alarm) en de cache leegmaken. */
async function modelKlaar(env, ctx, data) {
  const getal = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);
  const nu = isoZonderMillis(new Date());
  const code = tekst(data.fout, 40);
  if (getal(data.beoordeeld) > 0 || code) {
    const was = (await leesMeta(env, 'taalmodel')) ?? {};
    await zetMeta(env, 'taalmodel', {
      laatst_gelukt: getal(data.beoordeeld) > 0 ? nu : was.laatst_gelukt ?? null,
      // Sinds wanneer het misgaat, zonder een antwoord ertussen
      mis_sinds: getal(data.beoordeeld) > 0 ? null : was.mis_sinds ?? nu,
      fout: getal(data.beoordeeld) > 0 ? null : code,
    });
  }
  try {
    await telDag(env, 'taalmodel', getal(data.rijen_gelezen), getal(data.rijen_geschreven) + 1);
  } catch (e) {
    console.error('Telling van de rijen mislukt:', e);
  }
  await leegCache(ctx);
  return antwoord({ ok: true });
}

/* ───────────────────────── tussen twee rondes: snel "Hebben we" ─────────────────────────
 *
 * Een ronde en het taalmodel bewaren per regio wat er voor het vergelijken nodig is, ingepakt in één
 * rij (`snelstof_<regio>`). snel.py vergelijkt daar elke vijf minuten onze nieuwste artikelen mee en
 * stuurt terug welke verhalen wij nu ook hebben (`snel_<regio>`). De Worker legt dat over de bewaarde
 * lijsten heen, net als de antwoorden van de redactie. Zo hoeft de cache niet leeg, en kost het per
 * keer een paar rijen in plaats van tienduizenden.
 */

const SNEL_UREN = 6;                      // zo lang blijft een vinkje staan als er geen nieuwe ronde komt
const SNELWERK_MAX = 400;                // vragen die hooguit op het taalmodel wachten
const SNEL_START_MS = 6 * 60000;         // zo lang mag een machine doen over het starten
const SNELSTOF_MAX = 1900000;            // een rij van D1 mag hooguit 2 MB zijn

async function bewaarSnelstof(env, data) {
  const regio = tekst(data.regio, 20);
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  if (typeof data.stof !== 'string' || !data.stof || data.stof.length > SNELSTOF_MAX) {
    return fout(400, 'stof ontbreekt of is te groot.');
  }
  await zetMeta(env, `snelstof_${regio}`, { op: isoZonderMillis(new Date()), stof: data.stof });
  return antwoord({ ok: true });
}

async function leesSnel(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const [bewaard, stand] = await Promise.all([leesMeta(env, `snelstof_${regio}`), leesMeta(env, `snel_${regio}`)]);
  return antwoord({ op: bewaard?.op ?? null, stof: bewaard?.stof ?? null, stand });
}

/** Bewaart wat snel.py vond. `gedaan` en `teksten` zijn voor snel.py zelf, `gehad` is voor de site. */
async function ontvangSnel(env, data) {
  const regio = tekst(data.regio, 20);
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const stand = data.stand ?? {};
  if (!RONDE_PATROON.test(stand.op ?? '') || !RONDE_PATROON.test(stand.stof_op ?? '')) return fout(400, 'op ontbreekt.');
  const kaart = (ruw) => Object.fromEntries(Object.entries(ruw && typeof ruw === 'object' ? ruw : {}).slice(0, 400)
    .map(([adres, waarde]) => [alleenWeb(adres), tekst(waarde, 500)]).filter(([adres, waarde]) => adres && waarde));
  // Vond het taalmodel intussen iets, dan blijft dat staan
  const gehad = voegVinkjes((await leesMeta(env, `snel_${regio}`))?.gehad, leesVinkjes(stand.gehad));
  await zetMeta(env, `snel_${regio}`, {
    op: stand.op, stof_op: stand.stof_op, gehad, gedaan: kaart(stand.gedaan), teksten: kaart(stand.teksten),
  });
  return antwoord({ ok: true, gehad: gehad.length });
}

/** Vinkjes van buiten, nagelopen. */
function leesVinkjes(ruw) {
  return (Array.isArray(ruw) ? ruw : []).slice(0, 500).map((g) => ({
    id: Number.parseInt(g?.id, 10),
    op: RONDE_PATROON.test(g?.op ?? '') ? g.op : null,
    eigen: {
      titel: tekst(g?.eigen?.titel, 500), url: alleenWeb(g?.eigen?.url), site_id: tekst(g?.eigen?.site_id, 80),
      tijd: RONDE_PATROON.test(g?.eigen?.tijd ?? '') ? g.eigen.tijd : null,
    },
  })).filter((g) => g.id > 0 && g.op && g.eigen.titel && g.eigen.url);
}

/** Wat er al stond plus wat erbij komt; per verhaal telt het laatste. */
function voegVinkjes(oud, erbij) {
  const grens = urenGeleden(SNEL_UREN);
  const samen = new Map([...(oud ?? []), ...erbij].filter((g) => g.op >= grens).map((g) => [g.id, g]));
  return [...samen.values()].slice(-500);
}

/** De wachtrij voor het taalmodel tussen twee rondes. snel.py zet er vragen in (`erbij`) en hoort of er
    een machine moet starten. De machine haalt ze eruit (`neem`) en zegt tot wanneer hij nog kijkt. */
async function snelWerk(env, data) {
  const nu = isoZonderMillis(new Date());
  const rij = (await leesMeta(env, 'snelwerk')) ?? { werk: [], tot: null };
  if (Array.isArray(data.erbij)) {
    const starten = !(rij.tot > nu);
    const tot = starten ? isoZonderMillis(new Date(Date.now() + SNEL_START_MS)) : rij.tot;
    await zetMeta(env, 'snelwerk', { werk: [...rij.werk, ...data.erbij].slice(-SNELWERK_MAX), tot });
    if (starten) {
      // Voor het alarm: starts sinds het model zijn werk voor het laatst afmaakte (snelKlaar)
      const was = await leesMeta(env, 'snelmodel');
      await zetMeta(env, 'snelmodel', { starts: (was?.starts ?? 0) + 1, sinds: was?.starts ? was.sinds : nu });
    }
    return antwoord({ ok: true, starten });
  }
  const tot = RONDE_PATROON.test(data.tot ?? '') ? data.tot : null;
  if (rij.werk.length > 0 || rij.tot !== tot) await zetMeta(env, 'snelwerk', { werk: [], tot });
  return antwoord({ ok: true, werk: rij.werk });
}

/** Vinkjes die het taalmodel tussen twee rondes vond, bij die van de vaste regels. */
async function ontvangSnelModel(env, data) {
  const regio = tekst(data.regio, 20);
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const stand = await leesMeta(env, `snel_${regio}`);
  if (!stand) return antwoord({ ok: true, gehad: 0 });
  const gehad = voegVinkjes(stand.gehad, leesVinkjes(data.gehad));
  await zetMeta(env, `snel_${regio}`, { ...stand, gehad });
  return antwoord({ ok: true, gehad: gehad.length });
}

/** Het eind van een run van snel.py. Voor het alarm: `mis` is per regio waarom die niet lukte (van de
    vergelijking), `model_klaar` zegt dat het taalmodel zijn werk afmaakte. */
async function snelKlaar(env, data) {
  const getal = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);
  if (data.mis && typeof data.mis === 'object') {
    const was = (await leesMeta(env, 'snelstand'))?.mis ?? {};
    const mis = {};
    for (const { id, naam } of REGIO_LIJST) {
      const reden = tekst(data.mis[id], 120);
      if (reden) mis[id] = { naam, n: (was[id]?.n ?? 0) + 1, reden };
    }
    await zetMeta(env, 'snelstand', { op: isoZonderMillis(new Date()), mis });
  }
  if (data.model_klaar === true) await zetMeta(env, 'snelmodel', { starts: 0, sinds: null });
  await telDag(env, 'snel', getal(data.rijen_gelezen), getal(data.rijen_geschreven) + 1);
  return antwoord({ ok: true });
}

/** Legt de vinkjes van na de laatste ronde over een bewaard antwoord heen. Is het antwoord later
    berekend dan het vinkje, dan wist de ronde (of het taalmodel) het zelf al en telt dat oordeel. */
function metSnel(pad, data, gehad) {
  const berekend = (pad === '/api/missen' ? data.gekoppeld_op : data.berekend) ?? '';
  const erbij = new Map(gehad.filter((g) => g.op > berekend).map((g) => [g.id, g.eigen]));
  if (erbij.size === 0) return data;
  const pas = (o, ids) => {
    const eigen = o.oordeel === 'gehad' ? null : ids.map((id) => erbij.get(id)).find(Boolean);
    return eigen ? { ...o, oordeel: 'gehad', eigen, score: null, taalmodel: false } : o;
  };
  if (pad === '/api/missen') {
    const verhalen = (data.verhalen ?? []).map((v) => pas(v, [v.id]));
    const neven = (data.neven ?? []).map((v) => pas(v, [v.id]));
    // Een verhaal van de tweede eigen site dat nog niet gekoppeld was staat nog niet in de lijst
    const bekend = new Set([...verhalen, ...neven].map((v) => v.id));
    for (const [id, eigen] of erbij) if (!bekend.has(id)) neven.push({ id, oordeel: 'gehad', eigen });
    return { ...data, verhalen, neven };
  }
  const lijst = (rij) => (rij ?? []).map((o) => pas(o, o.ids ?? []));
  return pad === '/api/kansen'
    ? { ...data, kansen: lijst(data.kansen).filter((k) => k.oordeel !== 'gehad') }
    : { ...data, onderwerpen: lijst(data.onderwerpen) };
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
       CROSS JOIN posities p ON p.site_id = s.site_id
         AND p.tijdstip = ${STAAT_ONDER('s.site_id', 's.laatste_tijdstip')}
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
  // Eén kans of onderwerp nalopen. Bij een onderwerp kan het oordeel ook 'gehad' zijn.
  const schoon = (k, oordelen) => {
    const titel = tekst(k?.titel, 300);
    const url = alleenWeb(k?.url);
    if (!titel || !url) return null;
    return {
      punten: Math.round(getal(k.punten, 100000) * 10) / 10,
      titel,
      url,
      premium: Boolean(k.premium),
      bron: tekst(k.bron, 120),
      oordeel: oordelen.includes(k.oordeel) ? k.oordeel : 'gemist',
      eigen: k.eigen && tekst(k.eigen.titel, 300) && alleenWeb(k.eigen.url)
        ? { titel: tekst(k.eigen.titel, 300), url: alleenWeb(k.eigen.url) } : null,
      sinds: RONDE_PATROON.test(k.sinds || '') ? k.sinds : null,
      titels: Math.round(getal(k.titels, 500)),
      uitgevers: Math.round(getal(k.uitgevers, 500)),
      ids: (Array.isArray(k.ids) ? k.ids : []).slice(0, 20)
        .map((id) => Number.parseInt(id, 10)).filter((id) => Number.isInteger(id) && id > 0),
      lijsten: (Array.isArray(k.lijsten) ? k.lijsten : []).slice(0, 12).map((l) => ({
        site_id: tekst(l?.site_id, 80), naam: tekst(l?.naam, 120), plek: Math.round(getal(l?.plek, 100)),
      })).filter((l) => l.naam && l.plek > 0),
      ook: (Array.isArray(k.ook) ? k.ook : []).slice(0, 6).map((o) => ({
        titel: tekst(o?.titel, 300), url: alleenWeb(o?.url), bron: tekst(o?.bron, 120),
      })).filter((o) => o.titel && o.url),
      // Collega-omroepen die dit verhaal al hebben (collega.py); alleen bij wat wij niet zeker hebben
      collega: (Array.isArray(k.collega) ? k.collega : []).slice(0, 3).map((c) => ({
        regio: REGIOS.has(c?.regio) ? c.regio : null, titel: tekst(c?.titel, 300), url: alleenWeb(c?.url),
      })).filter((c) => c.regio && c.regio !== regio && c.titel && c.url),
    };
  };
  const lijst = (Array.isArray(data.kansen) ? data.kansen.slice(0, 40) : [])
    .map((k) => schoon(k, ['twijfel', 'gemist'])).filter(Boolean);
  const berekend = isoZonderMillis(new Date());
  await zetMeta(env, `kansen_${regio}`, {
    berekend,
    verhalen: Math.round(getal(data.verhalen, 100000)),
    kansen: lijst,
  });
  // Alle onderwerpen die nu in de lijsten staan, ook wat wij al hebben: voor het Nu-scherm en het
  // bord per verhaal. Een scraper van voor deze uitbreiding stuurt ze niet mee; dan blijft staan
  // wat er stond.
  let alle = null;
  if (Array.isArray(data.onderwerpen)) {
    alle = data.onderwerpen.slice(0, ONDERWERPEN_MAX)
      .map((k) => {
        const o = schoon(k, ['gehad', 'twijfel', 'gemist']);
        return o && { ...o, licht: Boolean(k.licht), landelijk: Boolean(k.landelijk) };
      }).filter(Boolean);
    // Per bron het bereik en de uitgever, om verhalen te wegen die al uit de lijsten zijn (/api/sinds)
    const bronnen = Object.fromEntries(Object.entries(data.bronnen && typeof data.bronnen === 'object' ? data.bronnen : {})
      .slice(0, 300).filter(([id]) => /^[a-z0-9_]{1,80}$/.test(id))
      .map(([id, b]) => [id, { bereik: getal(b?.bereik, 1e8), uitgever: tekst(b?.uitgever, 80) || id }]));
    await zetMeta(env, `onderwerpen_${regio}`, { berekend, onderwerpen: alle, bronnen });
  }
  return antwoord({ ok: true, bewaard: lijst.length, onderwerpen: alle ? alle.length : null });
}

async function kansen(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return leesFout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const bewaard = await leesMeta(env, `kansen_${regio}`);
  return json({ regio, berekend: null, verhalen: 0, kansen: [], ...(bewaard ?? {}) }, 200, CACHE_KOPPEN);
}

/** Elk onderwerp dat nu in de lijsten van een regio staat, één keer, op volgorde van hoe breed het
    gelezen wordt. Berekend door de scraper aan het eind van elke ronde (kansen.py). */
async function onderwerpen(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return leesFout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const bewaard = await leesMeta(env, `onderwerpen_${regio}`);
  return json({ regio, berekend: null, onderwerpen: [], ...(bewaard ?? {}) }, 200, CACHE_KOPPEN);
}

/* ───────────────────────── experimenteel ───────────────────────── */

/**
 * Voor het onderdeel Experimenteel op de site: het verloop van elk onderwerp, de blijvers en wat er
 * bij de buren speelt. Het rekenwerk zit in experiment.py van de scraper, die per ronde de vorige
 * stand ophaalt en de nieuwe terugstuurt. Eén rij per regio (`experiment_<regio>`). Daarin staat niets
 * over wat een omroep zelf heeft, dus elke inlog mag het van elke regio lezen. Bij `collega` staat dat wel
 * (`hier`); de buitenkant laat het weg voor een inlog van een andere omroep.
 */
const EXPERIMENT_MAX = 1900000;          // bytes; een rij van D1 mag hooguit 2 MB zijn

async function ontvangExperiment(env, data) {
  const regio = tekst(data.regio, 20);
  if (!REGIOS.has(regio)) return fout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const { rondes, verhalen, buren } = data;
  if (![rondes, verhalen, buren].every(Array.isArray)) return fout(400, 'rondes, verhalen of buren ontbreekt.');
  const stand = { berekend: isoZonderMillis(new Date()), rondes, verhalen, buren };
  // In bytes: koppen hebben letters die er meer dan een kosten
  if (new TextEncoder().encode(JSON.stringify(stand)).length > EXPERIMENT_MAX) return fout(400, 'De stand is te groot.');
  await zetMeta(env, `experiment_${regio}`, stand);
  return antwoord({ ok: true, verhalen: verhalen.length, buren: buren.length });
}

async function experiment(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return leesFout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const [bewaard, stand] = await Promise.all([leesMeta(env, `experiment_${regio}`), leesMeta(env, 'collega')]);
  return json({
    regio, berekend: null, rondes: [], verhalen: [], buren: [], ...(bewaard ?? {}),
    collega: collegaVoor(regio, stand?.verhalen ?? [], urenGeleden(COLLEGA_UREN)),
  }, 200, CACHE_KOPPEN);
}

/* Goed gelezen bij collega-omroepen (universeel.py). Eén rij in `meta` voor alle regio's samen: elk
 * verhaal dat het afgelopen etmaal voor het eerst in de lijst van een eigen site kwam, of het taalmodel
 * vindt dat elke regio het kan maken (`u`), en welke artikelen van andere omroepen hetzelfde verhaal zijn. */

async function collegastof(env) {
  const vanaf = urenGeleden(COLLEGA_UREN);
  const [lijst, stand] = await Promise.all([
    env.DB.prepare(
      `SELECT a.id, a.titel, a.url, s.regio, s.naam AS bron, MIN(m.positie) AS plek, a.eerste_gezien AS sinds
       FROM ${METINGEN_KORT("s.soort = 'eigen'", '>= ?1')} m
       JOIN artikelen a ON a.id = m.artikel_id JOIN sites s ON s.site_id = m.site_id
       WHERE a.eerste_gezien >= ?1
       GROUP BY a.id ORDER BY a.eerste_gezien DESC LIMIT ${COLLEGA_MAX}`,
    ).bind(vanaf).all(),
    leesMeta(env, 'collega'),
  ]);
  return antwoord({ lijst: lijst.results, verhalen: stand?.verhalen ?? [] });
}

/** Bewaart de stand. Alles wordt nagelopen: de koppen en adressen komen van buiten. */
async function ontvangCollega(env, data) {
  if (!Array.isArray(data.verhalen)) return fout(400, 'verhalen ontbreekt.');
  const heel = (v) => (Number.isInteger(v) && v > 0 ? v : null);
  const artikel = (a) => {
    const uit = { id: heel(a?.id), regio: tekst(a?.regio, 20), titel: tekst(a?.titel, 300), url: tekst(a?.url, 1000) };
    return uit.id && REGIOS.has(uit.regio) && uit.titel && /^https?:\/\//.test(uit.url || '') ? uit : null;
  };
  const verhalen = [];
  for (const v of data.verhalen.slice(0, COLLEGA_MAX)) {
    const basis = artikel(v);
    if (!basis || !heel(v.plek) || Number.isNaN(Date.parse(v.sinds))) continue;
    verhalen.push({
      ...basis, bron: tekst(v.bron, 80), plek: v.plek, sinds: isoZonderMillis(new Date(v.sinds)),
      u: typeof v.u === 'boolean' ? v.u : null,
      zelfde: (Array.isArray(v.zelfde) ? v.zelfde : []).slice(0, 60).map(artikel).filter(Boolean),
      gezien: (Array.isArray(v.gezien) ? v.gezien : []).map(heel).filter(Boolean).slice(-400),
    });
  }
  await zetMeta(env, 'collega', { berekend: isoZonderMillis(new Date()), verhalen });
  return antwoord({ ok: true, opgeslagen: verhalen.length });
}

/** De verhalen die `regio` zelf kan maken, met hetzelfde onderwerp bij elkaar. `ook`: waar het nog meer
 * goed gelezen werd. `hier`: ons eigen artikel erover, als dat er is. */
function collegaVoor(regio, verhalen, vanaf) {
  const kaal = (url) => url.replace(/[?#].*$/, '').replace(/\/+$/, '');
  const over = verhalen.filter((v) => v.sinds >= vanaf);
  // Twee verhalen horen bij elkaar als het model het ene bij het andere vond, of als het dezelfde kop is
  // (twee sites van één omroep).
  const baas = over.map((_, i) => i);
  const vind = (i) => { while (baas[i] !== i) i = baas[i]; return i; };
  const opUrl = new Map(over.map((v, i) => [kaal(v.url), i]));
  const opKop = new Map();
  over.forEach((v, i) => {
    const kop = v.titel.toLowerCase();
    if (opKop.has(kop)) baas[vind(i)] = vind(opKop.get(kop)); else opKop.set(kop, i);
    if (v.u !== true) return;
    for (const z of v.zelfde) {
      const j = opUrl.get(kaal(z.url));
      if (j !== undefined) baas[vind(j)] = vind(i);
    }
  });
  const groepen = new Map();
  over.forEach((v, i) => { const b = vind(i); groepen.set(b, [...(groepen.get(b) ?? []), v]); });
  const kort = ({ regio: r, bron, titel, url, plek, sinds }) => ({ regio: r, bron, titel, url, plek, sinds });
  const uit = [];
  for (const groep of groepen.values()) {
    const anderen = groep.filter((v) => v.regio !== regio).sort((a, b) => a.plek - b.plek || (a.sinds < b.sinds ? 1 : -1));
    const eerste = anderen.find((v) => v.u === true);
    if (!eerste) continue;
    const bronnen = new Set([eerste.bron]);
    const ook = anderen.filter((v) => !bronnen.has(v.bron) && bronnen.add(v.bron));
    const hier = groep.find((v) => v.regio === regio)
      ?? groep.filter((v) => v.u === true).flatMap((v) => v.zelfde).find((z) => z.regio === regio);
    uit.push({ ...kort(eerste), ook: ook.map(kort), hier: hier ? { titel: hier.titel, url: hier.url } : null });
  }
  return uit.sort((a, b) => b.ook.length - a.ook.length || a.plek - b.plek || (a.sinds < b.sinds ? 1 : -1));
}

/* ───────────────────────── rondes starten ───────────────────────── */

/** Een ronde meldt in welke regio's groot nieuws speelt; bewaakRondes start dan om half een extra ronde. */
async function ontvangGroot(env, data) {
  const regios = [...new Set((Array.isArray(data.regios) ? data.regios : []).filter((r) => REGIOS.has(r)))];
  if (regios.length === 0) return fout(400, `regios moet ${REGIO_NAMEN} bevatten.`);
  const was = await leesMeta(env, 'groot');
  await zetMeta(env, 'groot', { dag: was?.dag ?? null, aantal: was?.aantal ?? 0, op: isoZonderMillis(new Date()), regios });
  return antwoord({ ok: true, regios });
}

/**
 * De bewaker. GitHub slaat geplande runs geregeld over (in december 2026 negen van de tien), dus
 * de klok van Cloudflare start de rondes: elke tien minuten kijkt de Worker of het tijd is, en
 * zo ja start hij de workflow Scrapen via de GitHub-API. Wanneer het tijd is staat in klok.js:
 * elk uur, dag en nacht. Tussen de ronde van middernacht en 06:00 (de nachtpauze) zijn dat lichte
 * rondes met alleen de snelle bronnen.
 * Draait er toch een ronde uit GitHubs eigen schema of een handmatige, dan telt die gewoon mee.
 *
 * Nodig: het secret START_TOKEN (een GitHub-sleutel die alleen in deze repo Actions mag starten)
 * en de variabele START_REPO; uitrollen.yml zet beide. Zonder sleutel doet de bewaker niets.
 */
const KLOK_CRON = '*/5 * * * *';

/** Laat GitHub de workflow snel.yml draaien (snel.py), behalve in de nachtpauze. Er wordt niets
    bijgehouden: gaat het een keer mis, dan volgt over vijf minuten de volgende. */
async function startSnel(env, moment) {
  if (!env.START_TOKEN || !env.START_REPO || inNachtpauze(moment)) return;
  if (await leesRem(env, moment) >= 3) return;
  const r = await fetch(
    `${env.START_API || 'https://api.github.com'}/repos/${env.START_REPO}/actions/workflows/snel.yml/dispatches`,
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
  if (!r.ok) console.error(`Snelle vergelijking starten mislukt: GitHub gaf ${r.status}`);
}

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
  const rem = await leesRem(env, nu);
  let extra = null;
  if (!magStarten(nu, laatsteRonde, start?.gelukt === false, rem)) {
    // Alleen om half kan er een extra ronde zijn: dan pas de melding lezen
    const groot = new Date(nu).getUTCMinutes() === 30 ? await leesMeta(env, 'groot') : null;
    extra = extraRonde(nu, groot, rem);
    if (!extra) return;
    const dag = utcDag(nu);
    await zetMeta(env, 'groot', { ...groot, op: null, dag, aantal: (groot.dag === dag ? groot.aantal : 0) + 1 });
  }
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
        body: JSON.stringify({ ref: 'main', ...(extra ? { inputs: { regio: extra.join(',') } } : {}) }),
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
  return true;        // er is een start geprobeerd: het alarm kijkt dan meteen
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
// Zonder nieuwe meting kijkt het alarm hooguit om het half uur opnieuw
const ALARM_RUST_MINUTEN = 28;

async function alarmStand(env, nu) {
  const db = env.DB;
  const [laatste, rondes, groot, meta, telling] = await db.batch([
    db.prepare('SELECT ronde FROM scrape_log ORDER BY id DESC LIMIT 1'),
    db.prepare('SELECT ronde, duur_seconden FROM rondes ORDER BY ronde DESC LIMIT 2'),
    db.prepare("SELECT naam, laatste_poging, laatste_tijdstip FROM sites WHERE ritme = '2u'"),
    db.prepare("SELECT sleutel, waarde FROM meta WHERE sleutel IN ('start', 'archief', 'database_bytes', 'alarm', 'taalmodel', 'eigenstand', 'snelstand', 'snelmodel')"),
    tellingOpdracht(db),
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
    taalmodel: m.taalmodel ?? null,
    eigen: m.eigenstand ?? null,
    // Staat hij uit (JL_SNEL), dan is stilte geen storing
    snel: m.eigenstand?.snel_uit ? null : m.snelstand ?? null,
    snelmodel: m.eigenstand?.snel_uit ? null : m.snelmodel ?? null,
    databaseProcent: Number.isFinite(bytes) && bytes > 0 ? (bytes / D1_GRATIS_MAX_BYTES) * 100 : null,
    bewaarDagen: bewaarDagen(env),
    rem: remStand(tellingSamenvatting(telling.results, nu), nu),
    // Gelezen en geschreven rijen: vandaag (UTC) en de laatste hele dag, tegen de gratis grens
    rijen: (() => {
      const t = tellingSamenvatting(telling.results, nu);
      const per = (wat) => ({ vandaag: t.vandaag[wat], vorige: t.vorige?.[wat] ?? null, grens: t.grens[wat] });
      return { gelezen: per('gelezen'), geschreven: per('geschreven') };
    })(),
  };
  const vorig = m.alarm && typeof m.alarm === 'object' ? m.alarm : {};
  return { vorig, ...alarmWerkBij(vorig, alarmProblemen(stand, nu), nu) };
}

async function bewaakAlarm(env, ctx, moment, nuKijken = false) {
  const nu = Number.isFinite(moment) && moment > 0 ? moment : Date.now();
  // Elke tien minuten alles nalopen kostte bijna honderdduizend gelezen rijen per dag. Daarom
  // eerst twee rijen lezen. Alles nalopen gebeurt alleen als er iets veranderd kan zijn: er is
  // een meting bijgekomen, de bewaker probeerde net een ronde te starten, het is te lang stil
  // (en dat stond nog niet open), of de vorige keer is ALARM_RUST_MINUTEN geleden.
  const [laatsteMeting, vorigeStand] = await Promise.all([
    env.DB.prepare('SELECT ronde FROM scrape_log ORDER BY id DESC LIMIT 1').first(),
    leesMeta(env, 'alarm'),
  ]);
  const gekeken = vorigeStand?.gekeken ?? null;
  const sindsGekeken = gekeken?.tijd ? (nu - Date.parse(gekeken.tijd)) / 60000 : Infinity;
  const stilte = laatsteMeting?.ronde ? (nu - Date.parse(laatsteMeting.ronde)) / 60000 : Infinity;
  const nieuwStil = !inNachtpauze(nu) && stilte >= ALARM_STIL_MINUTEN && !vorigeStand?.open?.stil;
  if (!nuKijken && !nieuwStil && gekeken && gekeken.ronde === (laatsteMeting?.ronde ?? null)
      && sindsGekeken >= 0 && sindsGekeken < ALARM_RUST_MINUTEN) return;

  const voor = env.teller?.gelezen ?? 0;
  const { vorig, open, dicht, melden, veranderd } = await alarmStand(env, nu);
  const bewaar = {
    ...vorig, open, dicht,
    gekeken: { tijd: isoZonderMillis(new Date(nu)), ronde: laatsteMeting?.ronde ?? null },
  };
  // De stand gaat nu elke keer terug de database in (wanneer er gekeken is hoort daarbij)
  let schrijven = true;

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
  try {
    await telDag(env, 'bewaker', (env.teller?.gelezen ?? 0) - voor + 2, 2);
  } catch (e) {
    console.error('Telling van de bewaker mislukt:', e);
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
 *   ?netbinnen=1&van=...&tot=... wat uitgevers in dat tijdvak als nieuw toonden (Net binnen)
 *   ?mislukt=1&van=...&tot=... de metingen in dat tijdvak die niets opleverden, met de melding
 * Metingen gaan per ronde, zodat een antwoord klein blijft.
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
      `SELECT ?1 AS tijdstip, s.regio, s.site_id, s.naam AS bron, s.soort, p.positie,
              a.id AS artikel_id, a.titel, a.url, a.premium, a.sectie, a.uitgever,
              a.publicatie_tijd, a.eerste_gezien,
              k.oordeel, k.score, e.url AS eigen_url
       FROM sites s
       CROSS JOIN posities p ON p.site_id = s.site_id AND p.tijdstip = ${STAAT_ONDER('s.site_id', '?1')}
       JOIN artikelen a ON a.id = p.artikel_id
       LEFT JOIN oordelen k ON k.artikel_id = a.id AND k.regio = s.regio
       LEFT JOIN eigen_artikelen e ON e.id = k.eigen_id
       ORDER BY s.regio, s.volgorde, s.site_id, p.positie
       LIMIT 5000`,
    ).bind(ronde).all();
    return antwoord({ ronde, rijen: rijen.results });
  }

  if (url.searchParams.get('eigen')) {
    if (!tijdvak) return fout(400, 'van en tot ontbreken of hebben niet de vorm 2026-12-09T14:17:00Z.');
    const rijen = await db.prepare(
      `SELECT e.eerste_gezien, e.regio, e.site_id, s.naam AS site, e.titel, e.url, e.sectie,
              e.publicatie_tijd, COALESCE(t.intro, '') AS intro, COALESCE(t.trefwoorden, '') AS trefwoorden
       FROM eigen_artikelen e LEFT JOIN sites s ON s.site_id = e.site_id
       LEFT JOIN eigen_tekst t ON t.sleutel = e.sleutel
       WHERE e.eerste_gezien >= ?1 AND e.eerste_gezien < ?2
       ORDER BY e.eerste_gezien, e.site_id, e.id
       LIMIT 5000`,
    ).bind(van, tot).all();
    return antwoord({ van, tot, rijen: rijen.results });
  }

  if (url.searchParams.get('netbinnen')) {
    if (!tijdvak) return fout(400, 'van en tot ontbreken of hebben niet de vorm 2026-12-09T14:17:00Z.');
    // Met de regio's erbij gebruikt de database de index (regio, eerste_gezien) in plaats van
    // alle rijen langs te lopen
    const regios = [...REGIOS];
    const rijen = await db.prepare(
      `SELECT g.eerste_gezien, g.regio, g.site_id, s.naam AS bron, g.titel, g.url, g.premium,
              g.sectie, g.publicatie_tijd, g.publicatie_dag, a.id AS artikel_id,
              a.eerste_gezien AS in_lijst
       FROM gepubliceerd g
       LEFT JOIN sites s ON s.site_id = g.site_id
       LEFT JOIN artikelen a ON a.sleutel = g.sleutel
       WHERE g.regio IN (${regios.map((_, i) => `?${i + 3}`).join(', ')})
         AND g.eerste_gezien >= ?1 AND g.eerste_gezien < ?2
       ORDER BY g.eerste_gezien, g.regio, g.site_id, g.url
       LIMIT 10000`,
    ).bind(van, tot, ...regios).all();
    return antwoord({ van, tot, rijen: rijen.results });
  }

  if (url.searchParams.get('mislukt')) {
    if (!tijdvak) return fout(400, 'van en tot ontbreken of hebben niet de vorm 2026-12-09T14:17:00Z.');
    const rijen = await db.prepare(
      `SELECT l.ronde, l.site_id, s.regio, s.naam AS bron, s.soort, l.foutmelding, l.duur_seconden
       FROM scrape_log l LEFT JOIN sites s ON s.site_id = l.site_id
       WHERE l.ronde >= ?1 AND l.ronde < ?2 AND l.succes = 0
       ORDER BY l.ronde, l.site_id
       LIMIT 10000`,
    ).bind(van, tot).all();
    return antwoord({ van, tot, rijen: rijen.results });
  }

  if (tijdvak) {
    // Van tijdstip naar het volgende tijdstip springen in de index, in plaats van alle plekken
    // van de dag te lezen om er een stuk of vierentwintig rondes uit te halen
    const rondes = await db.prepare(
      `WITH RECURSIVE stap(tijdstip) AS (
         SELECT MIN(ronde) FROM scrape_log WHERE ronde >= ?1 AND ronde < ?2
         UNION ALL
         SELECT (SELECT MIN(l.ronde) FROM scrape_log l WHERE l.ronde > stap.tijdstip AND l.ronde < ?2)
         FROM stap WHERE stap.tijdstip IS NOT NULL)
       SELECT tijdstip FROM stap WHERE tijdstip IS NOT NULL ORDER BY tijdstip`,
    ).bind(van, tot).all();
    return antwoord({ van, tot, rondes: rondes.results.map((r) => r.tijdstip) });
  }

  // Uit scrape_log, want posities heeft geen index op tijdstip
  const oudste = await db.prepare('SELECT MIN(ronde) AS t FROM scrape_log WHERE ronde >= ?1')
    .bind(dagenGeleden(bewaarDagen(env))).first();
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
  // De patronen werden hier tot 23 december 2026 voor elke regio vooruit berekend. Dat las elke
  // nacht miljoenen rijen, ook voor regio's waar niemand naar keek, en was die dag de helft van
  // wat Cloudflare gratis laat lezen. Nu rekent /api/patronen ze uit als iemand het scherm opent
  // en ze ouder zijn dan PATRONEN_HOUDBAAR_UUR.
  // Alles wat deze nacht schreef (het verwijderen en de verslagen)
  try {
    await telDag(env, 'nacht', env.teller?.gelezen ?? 0, (env.teller?.n ?? verslag.rijen_geschreven) + 2);
    // Tellingen van meer dan tien dagen terug weggooien
    await env.DB.prepare("DELETE FROM meta WHERE sleutel >= 'telling_' AND sleutel < ?1")
      .bind(`telling_${utcDag(Date.now() - TELLING_DAGEN * 86400000)}`).run();
  } catch (e) {
    console.error('Telling van het opschonen mislukt:', e);
  }
  await leegCache(ctx);
  console.log('Nachtwerk klaar:', JSON.stringify(verslag));
  return verslag;
}

// Alle plekken van voor een moment. Per bron, want zonder index op tijdstip zou een gewone DELETE
// alle plekken van dertig dagen langslopen. De bronnen komen uit posities zelf: daar kunnen ook
// bronnen in staan die niet meer in sites staan (JL_UIT).
const VERWIJDER_PLEKKEN = `
  WITH RECURSIVE bron(id) AS (
    SELECT MIN(site_id) FROM posities
    UNION ALL
    SELECT (SELECT MIN(site_id) FROM posities WHERE site_id > bron.id) FROM bron WHERE bron.id IS NOT NULL)
  DELETE FROM posities WHERE (site_id, tijdstip, positie) IN (
    SELECT p.site_id, p.tijdstip, p.positie
    FROM bron CROSS JOIN posities p ON p.site_id = bron.id
    WHERE p.tijdstip < ?1)`;

async function schoonOp(env) {
  const dagen = bewaarDagen(env);
  const grens = dagenGeleden(dagen);
  const db = env.DB;
  const verwijderen = await db.batch([
    // De plekken blijven ANKER_UREN langer staan: `gelijk` kan er nog naar wijzen. Hun artikelen nog
    // iets langer, want laatste_gezien van een artikel kan ARTIKEL_VERS_UREN achterlopen
    db.prepare(VERWIJDER_PLEKKEN).bind(eerder(grens, ANKER_UREN + 1)),
    db.prepare('DELETE FROM artikelen WHERE laatste_gezien < ?1').bind(eerder(grens, ANKER_UREN + ARTIKEL_VERS_UREN + 2)),
    db.prepare('DELETE FROM scrape_log WHERE ronde < ?1').bind(grens),
    db.prepare('DELETE FROM rondes WHERE ronde < ?1').bind(grens),
    db.prepare('DELETE FROM inlogpogingen WHERE venster < ?1')
      .bind(Math.floor(Date.now() / 600000) - 144),
    db.prepare('DELETE FROM eigen_artikelen WHERE laatste_gezien < ?1').bind(grens),
    db.prepare('DELETE FROM gepubliceerd WHERE eerste_gezien < ?1').bind(grens),
    db.prepare('DELETE FROM oordelen WHERE artikel_id NOT IN (SELECT id FROM artikelen)'),
    db.prepare('DELETE FROM gebruik WHERE dag < ?1').bind(dagTerug(GEBRUIK_BEWAAR_DAGEN)),
    db.prepare('DELETE FROM gebruik_tel WHERE dag < ?1').bind(dagTerug(TELLING_BEWAAR_DAGEN)),
    // Als laatste, zodat de volgorde hierboven gelijk blijft
    db.prepare('DELETE FROM gelijk WHERE tijdstip < ?1').bind(grens),
    db.prepare('DELETE FROM modeloordelen WHERE artikel_id NOT IN (SELECT id FROM artikelen)'),
    // De intro's van eigen artikelen die weg zijn
    db.prepare('DELETE FROM eigen_tekst WHERE sleutel NOT IN (SELECT sleutel FROM eigen_artikelen)'),
    db.prepare('DELETE FROM onderwerplabels WHERE artikel_id NOT IN (SELECT id FROM artikelen)'),
  ]);
  const [pos, art, log, rondes, , eigen, koppel] = verwijderen;
  // Verwijderen telt bij Cloudflare ook als schrijven
  const geschreven = verwijderen.reduce((som, u) => som + (Number(u?.meta?.rows_written) || 0), 0);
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
  // Elke opdracht begint bij de bronnen van de regio (CROSS JOIN legt die volgorde vast) en leest
  // per bron alleen zijn eigen plekken. Zonder dat begint SQLite bij alle plekken van alle
  // regio's: dat kostte op 23 december 2026 per regio ruim 300.000 gelezen rijen, ook voor een
  // regio zonder bronnen. De artikelen worden pas opgezocht als de plekken per verhaal zijn
  // opgeteld, dus één keer per verhaal en niet één keer per plek.
  // De uren zijn een schatting. Een snelle bron ('2u') werd tot eind december 2026 om de twee uur
  // gemeten en sindsdien elk uur; daarom tellen daar de blokken van twee uur waarin het
  // verhaal in de lijst stond, niet de metingen.
  const [verhalen, rubrieken, bronnen] = await db.batch([
    db.prepare(
      `WITH per_bron AS (
         SELECT p.artikel_id, p.site_id,
                CASE p.ritme
                  WHEN '2u' THEN 2 * COUNT(DISTINCT substr(p.tijdstip, 1, 11) || (CAST(substr(p.tijdstip, 12, 2) AS INTEGER) / 2))
                  WHEN '8u' THEN 8 * COUNT(*) WHEN '24u' THEN 24 * COUNT(*) ELSE 6 * COUNT(*) END AS uren,
                MIN(p.positie) AS beste, MIN(p.tijdstip) AS eerste, MAX(p.tijdstip) AS laatste
         FROM ${METINGEN((t) => `s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT} AND ${t}.tijdstip >= ?2`)} p
         GROUP BY p.artikel_id, p.site_id),
       per_verhaal AS (
         SELECT b.artikel_id, MAX(b.uren) AS uren, COUNT(*) AS bronnen, MIN(b.beste) AS beste,
                MIN(b.eerste) AS eerste, MAX(b.laatste) AS laatste
         FROM per_bron b
         GROUP BY b.artikel_id ORDER BY uren DESC, bronnen DESC, beste LIMIT 40)
       SELECT a.id, a.titel, a.url, a.uitgever, a.sectie, a.premium,
              v.uren, v.bronnen, v.beste, v.eerste, v.laatste
       FROM per_verhaal v JOIN artikelen a ON a.id = v.artikel_id
       ORDER BY v.uren DESC, v.bronnen DESC, v.beste`,
    ).bind(regio, vanaf),
    db.prepare(
      `WITH per_soort AS (
         SELECT p.artikel_id, p.soort, COUNT(*) AS plekken
         FROM ${METINGEN((t) => `s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT} AND ${t}.tijdstip >= ?2`)} p
         GROUP BY p.artikel_id, p.soort)
       SELECT COALESCE(a.sectie, 'onbekend') AS rubriek, b.soort,
              SUM(b.plekken) AS plekken, COUNT(*) AS verhalen
       FROM per_soort b JOIN artikelen a ON a.id = b.artikel_id
       GROUP BY rubriek, b.soort ORDER BY plekken DESC LIMIT 60`,
    ).bind(regio, vanaf),
    db.prepare(
      `WITH per_bron AS (
         SELECT p.site_id, p.artikel_id, COUNT(*) AS plekken,
                MIN(p.tijdstip) AS eerste, MAX(p.tijdstip) AS laatste
         FROM ${METINGEN((t) => `s.regio = ?1 AND ${t}.tijdstip >= ?2`)} p
         GROUP BY p.site_id, p.artikel_id),
       per_site AS (
         SELECT b.site_id, COUNT(*) AS verhalen, SUM(b.plekken) AS plekken,
                SUM(b.plekken * a.premium) AS premium_plekken,
                MIN(b.eerste) AS eerste, MAX(b.laatste) AS laatste
         FROM per_bron b JOIN artikelen a ON a.id = b.artikel_id
         GROUP BY b.site_id)
       SELECT s.site_id, s.naam, s.soort, s.ritme,
              (SELECT COUNT(DISTINCT p2.tijdstip) FROM posities p2
               WHERE p2.site_id = s.site_id AND p2.tijdstip >= ?2)
              + (SELECT COUNT(*) FROM gelijk g WHERE g.site_id = s.site_id AND g.tijdstip >= ?2) AS metingen,
              t.verhalen, t.plekken, t.premium_plekken, t.eerste, t.laatste
       FROM per_site t JOIN sites s ON s.site_id = t.site_id
       ORDER BY s.volgorde`,
    ).bind(regio, vanaf),
  ]);
  // Het bereik van de hele regio volgt uit de bronnen; daar hoeft geen eigen opdracht voor
  const perBron = bronnen.results;
  const eersten = perBron.map((b) => b.eerste).filter(Boolean).sort();
  const laatsten = perBron.map((b) => b.laatste).filter(Boolean).sort();
  const uitkomst = {
    regio,
    berekend_op: isoZonderMillis(new Date()),
    bewaar_dagen: bewaarDagen(env),
    eerste_meting: eersten[0] ?? null,
    laatste_meting: laatsten.at(-1) ?? null,
    plekken: perBron.reduce((som, b) => som + (Number(b.plekken) || 0), 0),
    verhalen: verhalen.results.map((v) => ({ ...v, premium: v.premium === 1 })),
    rubrieken: rubrieken.results,
    bronnen: perBron,
  };
  await zetMeta(env, `patronen_${regio}`, uitkomst);
  return uitkomst;
}

/* ───────────────────────── lezen ───────────────────────── */

async function status(env) {
  const db = env.DB;
  const [rondes, fouten, aantalSites, meta, eigen, perDag, week, maand, perRegio, telling] = await db.batch([
    db.prepare('SELECT * FROM rondes ORDER BY ronde DESC LIMIT 36'),
    db.prepare(
      `SELECT site_id, naam, regio, laatste_poging, laatste_tijdstip, laatste_fout
       FROM sites WHERE laatste_fout IS NOT NULL ORDER BY regio, volgorde`,
    ),
    db.prepare('SELECT COUNT(*) AS n FROM sites'),
    db.prepare(
      `SELECT sleutel, waarde FROM meta
       WHERE sleutel IN ('database_bytes', 'laatste_opschoning', 'archief', 'start', 'uit', 'alarm')
          OR substr(sleutel, 1, 10) = 'gekoppeld_'`,
    ),
    db.prepare(
      `SELECT e.site_id, e.regio, COUNT(*) AS artikelen, MAX(e.laatste_gezien) AS laatste_gezien,
              SUM(CASE WHEN t.intro != '' THEN 1 ELSE 0 END) AS met_intro
       FROM eigen_artikelen e LEFT JOIN eigen_tekst t ON t.sleutel = e.sleutel
       GROUP BY e.site_id ORDER BY e.regio, e.site_id`,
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
    tellingOpdracht(db),
  ]);
  const vandaag = nederlandseDag();
  const m = {};
  for (const r of meta.results) {
    try { m[r.sleutel] = JSON.parse(r.waarde); } catch { m[r.sleutel] = null; }
  }
  const bytes = m.database_bytes ?? null;
  const rijen = tellingSamenvatting(telling.results);
  const rem = remStand(rijen, Date.now());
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
      volgende: isoZonderMillis(new Date(volgendeRonde(Date.now(), rem, remMorgen(rijen)))),
      rem,
    },
    // Bronnen die met JL_UIT zijn uitgezet: hoeveel, van welke uitgever en sinds wanneer
    uit: uitSamenvatting(m.uit),
    // Het alarm: welke problemen open staan, of ze gemeld zijn en wanneer er is gekeken
    alarm: alarmSamenvatting(m.alarm),
    // Hoeveel rijen er per dag (UTC) gelezen en geschreven zijn, tegen de gratis grenzen
    rijen,
  };
}

/**
 * Ligt het verversen stil, waarom en tot wanneer (klok.js)? De site vraagt dit alleen als zijn lijsten
 * ouder zijn dan een uur en een kwartier. Het antwoord blijft vijf minuten in de cache en kost ongeveer
 * twaalf gelezen rijen.
 */
async function ritme(env) {
  const nu = Date.now();
  const [laatste, telling] = await env.DB.batch([
    env.DB.prepare('SELECT ronde FROM rondes ORDER BY ronde DESC LIMIT 1'),
    tellingOpdracht(env.DB),
  ]);
  const rijen = tellingSamenvatting(telling.results, nu);
  const ronde = laatste.results[0]?.ronde ?? null;
  const { reden, volgende } = stilstand(nu, ronde ? Date.parse(ronde) : null, {
    rem: remStand(rijen, nu),
    gisteren: remStand({ vandaag: rijen.vorige, vorige: null, grens: rijen.grens }),
    morgen: remMorgen(rijen),
  });
  return { laatste_ronde: ronde, reden, volgende: volgende ? isoZonderMillis(new Date(volgende)) : null };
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
  const [verhalen, eigen, gekoppeld, neven, onzeLijst] = await db.batch([
    db.prepare(
      `WITH recent AS (
         SELECT p.artikel_id, COUNT(DISTINCT p.site_id) AS bronnen, MIN(p.positie) AS beste,
                MAX(p.tijdstip) AS laatste, GROUP_CONCAT(DISTINCT p.naam) AS namen,
                MAX(CASE WHEN p.tijdstip = p.laatste_tijdstip THEN 1 ELSE 0 END) AS nu
         FROM ${METINGEN_KORT(`s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT}`, '>= ?2')} p
         GROUP BY p.artikel_id)
       SELECT a.id, a.titel, a.url, a.premium, a.sectie, a.uitgever, a.eerste_gezien,
              r.bronnen, r.beste, r.laatste, r.namen, r.nu, l.onderwerp,
              k.score, k.oordeel, m.oordeel AS model_oordeel,
              e.id AS eigen_id, e.titel AS eigen_titel, e.url AS eigen_url, e.site_id AS eigen_site,
              COALESCE(e.publicatie_tijd, e.eerste_gezien) AS eigen_tijd, substr(t.intro, 1, 400) AS eigen_intro
       FROM recent r
       JOIN artikelen a ON a.id = r.artikel_id
       LEFT JOIN onderwerplabels l ON l.artikel_id = a.id
       LEFT JOIN oordelen k ON k.artikel_id = a.id AND k.regio = ?1
       LEFT JOIN modeloordelen m ON m.artikel_id = a.id AND m.regio = ?1
         AND m.oordeel = k.oordeel AND (m.oordeel = 'gemist' OR m.eigen_id = k.eigen_id)
       LEFT JOIN eigen_artikelen e ON e.id = k.eigen_id
       -- Het begin van ons artikel, alleen bij twijfel: daar moet een mens kijken
       LEFT JOIN eigen_tekst t ON k.oordeel = 'twijfel' AND t.sleutel = e.sleutel
       ORDER BY r.nu DESC, r.bronnen DESC, r.beste, a.eerste_gezien DESC
       LIMIT 500`,
    ).bind(regio, vanaf),
    db.prepare(
      `SELECT site_id, COUNT(*) AS artikelen, MAX(laatste_gezien) AS laatste_gezien
       FROM eigen_artikelen WHERE regio = ?1 GROUP BY site_id`,
    ).bind(regio),
    db.prepare('SELECT waarde FROM meta WHERE sleutel = ?1').bind(`gekoppeld_${regio}`),
    db.prepare(
      `SELECT k.artikel_id AS id, k.oordeel, a.titel AS kop, a.url AS adres, a.eerste_gezien AS sinds,
              e.id AS eigen_id, e.titel, e.url, e.site_id,
              COALESCE(e.publicatie_tijd, e.eerste_gezien) AS tijd, substr(t.intro, 1, 400) AS intro
       FROM oordelen k JOIN eigen_artikelen e ON e.id = k.eigen_id
       JOIN artikelen a ON a.id = k.artikel_id
       LEFT JOIN eigen_tekst t ON k.oordeel = 'twijfel' AND t.sleutel = e.sleutel
       WHERE k.regio = ?1 AND k.oordeel != 'gemist' AND k.artikel_id IN (
         ${VERHALEN_IN('s.regio = ?1 AND s.site_id IN (SELECT value FROM json_each(?3))', '>= ?2')})`,
    ).bind(regio, vanaf, nevensites(regio)),
    // Wat er de afgelopen twee dagen in onze eigen lijst stond: zo ziet de site welke van onze verhalen
    // alleen bij een ander gelezen worden
    db.prepare(
      `SELECT a.url, MIN(m.positie) AS beste, MAX(m.tijdstip) AS laatste
       FROM ${METINGEN_KORT("s.regio = ?1 AND s.soort = 'eigen'", '>= ?2')} m
       JOIN artikelen a ON a.id = m.artikel_id
       GROUP BY m.artikel_id`,
    ).bind(regio, urenGeleden(ONZE_LIJST_UREN)),
  ]);

  let gekoppeldOp = null;
  try { gekoppeldOp = JSON.parse(gekoppeld.results[0]?.waarde ?? 'null'); } catch { /* blijft leeg */ }

  return json({
    regio,
    vanaf,
    gekoppeld_op: gekoppeldOp,
    eigen_sites: eigen.results,
    onze_lijst: onzeLijst.results,
    // Verhalen in de lijst van een nevensite (Den Haag FM, AT5) die de hoofdsite ook heeft
    neven: neven.results.map(({ id, oordeel, kop, adres, sinds, eigen_id, ...artikel }) => ({
      id, oordeel, titel: kop, url: adres, eerste_gezien: sinds, eigen: { id: eigen_id, ...artikel },
    })),
    verhalen: verhalen.results.map((v) => ({
      id: v.id, titel: v.titel, url: v.url, premium: v.premium === 1, sectie: v.sectie,
      uitgever: v.uitgever, eerste_gezien: v.eerste_gezien, onderwerp: v.onderwerp || null,
      bronnen: v.bronnen, beste: v.beste, laatste: v.laatste, nu: v.nu === 1,
      lijsten: v.namen ? v.namen.split(',') : [],
      oordeel: v.oordeel ?? null,
      score: v.score ?? null,
      // Dit oordeel komt van het taalmodel; `score` is dan een vast getal en geen gelijkenis
      taalmodel: Boolean(v.model_oordeel),
      eigen: v.eigen_url
        ? { id: v.eigen_id, titel: v.eigen_titel, url: v.eigen_url, site_id: v.eigen_site, tijd: v.eigen_tijd, intro: v.eigen_intro ?? null }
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
              a.publicatie_tijd, a.eerste_gezien, l.onderwerp
       FROM sites s
       CROSS JOIN posities p ON p.site_id = s.site_id
         AND p.tijdstip = ${STAAT_ONDER('s.site_id', 's.laatste_tijdstip')}
       JOIN artikelen a ON a.id = p.artikel_id
       LEFT JOIN onderwerplabels l ON l.artikel_id = a.id
       WHERE (?1 = 'alle' OR s.regio = ?1)
       ORDER BY s.site_id, p.positie`,
    ).bind(regio),
    // De meting vóór de laatste, per bron: daarmee bepaalt de site stijgers en nieuwkomers.
    db.prepare(
      `WITH vorige AS MATERIALIZED (
         SELECT s.site_id, MAX(
           COALESCE((SELECT MAX(p2.tijdstip) FROM posities p2
                     WHERE p2.site_id = s.site_id AND p2.tijdstip < s.laatste_tijdstip), ''),
           COALESCE((SELECT MAX(g2.tijdstip) FROM gelijk g2
                     WHERE g2.site_id = s.site_id AND g2.tijdstip < s.laatste_tijdstip), '')) AS tijdstip
         FROM sites s WHERE (?1 = 'alle' OR s.regio = ?1))
       SELECT v.site_id, v.tijdstip, p.positie, p.artikel_id
       FROM vorige v
       CROSS JOIN posities p ON p.site_id = v.site_id
         AND p.tijdstip = ${STAAT_ONDER('v.site_id', 'v.tijdstip')}`,
    ).bind(regio),
  ]);

  const perSite = new Map();
  for (const r of rijen.results) {
    if (!perSite.has(r.site_id)) perSite.set(r.site_id, []);
    perSite.get(r.site_id).push({
      positie: r.positie, id: r.id, titel: r.titel, url: r.url, premium: r.premium === 1,
      sectie: r.sectie, uitgever: r.uitgever, publicatie_tijd: r.publicatie_tijd,
      eerste_gezien: r.eerste_gezien, onderwerp: r.onderwerp || null,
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
      `SELECT tijdstip, positie, artikel_id
       FROM ${METINGEN((t) => `s.site_id = ?1 AND ${t}.tijdstip >= ?2`)}
       ORDER BY tijdstip DESC, positie LIMIT 5000`,
    ).bind(siteId, sinds),
    db.prepare(
      `SELECT id, titel, url, premium, sectie, uitgever, publicatie_tijd,
              eerste_gezien, laatste_gezien
       FROM artikelen WHERE id IN (
         SELECT artikel_id FROM ${METINGEN((t) => `s.site_id = ?1 AND ${t}.tijdstip >= ?2`)})`,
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
  // Metingen waarop de lijst niet veranderd was: het verhaal stond daar nog op dezelfde plek
  if (pos.results.length > 0) {
    const gelijk = await db.prepare(
      `SELECT g.site_id, g.tijdstip, g.van FROM json_each(?1) j
       CROSS JOIN gelijk g ON g.site_id = j.value AND g.tijdstip > ?2 ORDER BY g.tijdstip LIMIT 20000`,
    ).bind(JSON.stringify([...perBron.keys()]), pos.results[0].tijdstip).all();
    for (const g of gelijk.results) {
      const plek = perBron.get(g.site_id).get(g.van);
      if (plek !== undefined) perBron.get(g.site_id).set(g.tijdstip, plek);
    }
  }
  const laatstGezien = [...perBron.values()].flatMap((m) => [...m.keys()])
    .reduce((max, t) => (t > max ? t : max), artikel.laatste_gezien);
  const ids = [...perBron.keys()].slice(0, 80);
  let bronnen = [];
  if (ids.length > 0) {
    const lijst = JSON.stringify(ids);
    // Tot een dag na de laatste keer: zo is te zien dat het verhaal daarna uit de lijst was
    const tot = isoZonderMillis(new Date(Date.parse(laatstGezien) + 86400000));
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
            eerste_gezien, laatste_gezien
     FROM artikelen WHERE id IN (${vraagtekens})`,
  ).bind(...ids).all();
  return json({ artikelen: results.map((a) => ({ ...a, premium: a.premium === 1 })) },
    200, CACHE_KOPPEN);
}

/**
 * Elk verhaal dat de laatste zeven dagen in een lijst van deze regio stond, het nieuwste eerst, met
 * de lijsten en de hoogste plek. De browser zoekt er zelf in: het zoekwoord komt hier dus nooit
 * langs, en de database wordt niet bij elk woord opnieuw gelezen. De uitkomst blijft
 * WEEK_VERS_UREN bewaard. Wat er daarna bij kwam kent de site al uit /api/nu.
 */
async function week(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return leesFout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const sleutel = `week_${regio}`;
  const bewaard = await leesMeta(env, sleutel);
  if (bewaard?.berekend && Date.parse(bewaard.berekend) > Date.now() - WEEK_VERS_UREN * 3600000) {
    return json(bewaard, 200, CACHE_KOPPEN);
  }
  const sinds = dagenGeleden(WEEK_DAGEN);
  // Alleen `posities`: een lijst die gelijk bleef staat daar minstens elke ANKER_UREN opnieuw in
  const { results } = await env.DB.prepare(
    `WITH plekken AS (
       SELECT p.artikel_id, MIN(p.positie) AS beste, JSON_GROUP_ARRAY(DISTINCT s.site_id) AS sites
       FROM sites s CROSS JOIN posities p ON p.site_id = s.site_id
       WHERE s.regio = ?1 AND p.tijdstip >= ?2
       GROUP BY p.artikel_id)
     SELECT a.id, a.titel, a.url, a.premium, a.sectie, a.uitgever, a.eerste_gezien, w.beste, w.sites, l.onderwerp
     FROM plekken w CROSS JOIN artikelen a ON a.id = w.artikel_id
     LEFT JOIN onderwerplabels l ON l.artikel_id = a.id
     ORDER BY a.eerste_gezien DESC LIMIT ?3`,
  ).bind(regio, sinds, WEEK_MAX_VERHALEN).all();
  const uitkomst = {
    regio,
    sinds,
    berekend: isoZonderMillis(new Date()),
    verhalen: results.map((v) => ({ ...v, premium: v.premium === 1, onderwerp: v.onderwerp || null, sites: JSON.parse(v.sites) })),
  };
  await zetMeta(env, sleutel, uitkomst);
  return json(uitkomst, 200, CACHE_KOPPEN);
}

/**
 * Sinds je vorige dienst: elk verhaal dat na `sinds` bij een concurrent in de lijst stond, ook als het
 * er alweer uit is. Per lijst: de hoogste plek sinds toen en wanneer dat was, de plek bij de laatste
 * meting (`nu`) en de plek op het gekozen moment (`toen`). Wat daarvan op het scherm komt kiest de site.
 * `sinds` is een heel uur, zodat iedereen die hetzelfde moment kiest hetzelfde antwoord uit de cache krijgt.
 */
async function sinds(env, url) {
  const regio = url.searchParams.get('regio') || '';
  if (!REGIOS.has(regio)) return leesFout(400, `regio moet ${REGIO_NAMEN} zijn.`);
  const moment = url.searchParams.get('sinds') || '';
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:00:00Z$/.test(moment) || Number.isNaN(Date.parse(moment))) {
    return leesFout(400, 'sinds moet een heel uur zijn, in de vorm 2026-12-01T17:00:00Z.');
  }
  if (moment < urenGeleden(SINDS_MAX_UREN)) return leesFout(400, 'sinds mag hooguit vier dagen terug zijn.');
  const grens = isoZonderMillis(new Date(Date.parse(moment) + SINDS_MARGE_MINUTEN * 60000));
  const db = env.DB;
  const [plekken, toen, gekoppeld] = await db.batch([
    // De hoogste plek met het eerste moment erachter: '003|2026-12-28T10:00:55Z'
    db.prepare(
      `SELECT p.artikel_id, p.site_id, MIN(printf('%03d|%s', p.positie, p.tijdstip)) AS beste,
              MIN(CASE WHEN p.tijdstip = p.laatste_tijdstip THEN p.positie END) AS nu
       FROM ${METINGEN_KORT(`s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT}`, '> ?2')} p
       GROUP BY p.artikel_id, p.site_id`,
    ).bind(regio, grens),
    // De lijst zoals hij toen was: de laatste meting van elke bron tot dat moment, hooguit 30 uur oud
    db.prepare(
      `WITH stand AS MATERIALIZED (
         SELECT s.site_id, MAX(
           COALESCE((SELECT MAX(p2.tijdstip) FROM posities p2
                     WHERE p2.site_id = s.site_id AND p2.tijdstip <= ?2 AND p2.tijdstip >= ?3), ''),
           COALESCE((SELECT MAX(g2.tijdstip) FROM gelijk g2
                     WHERE g2.site_id = s.site_id AND g2.tijdstip <= ?2 AND g2.tijdstip >= ?3), '')) AS tijdstip
         FROM sites s WHERE s.regio = ?1 AND s.soort NOT IN ${GEEN_CONCURRENT})
       SELECT v.site_id, p.positie, p.artikel_id
       FROM stand v
       CROSS JOIN posities p ON p.site_id = v.site_id
         AND p.tijdstip = ${STAAT_ONDER('v.site_id', 'v.tijdstip')}`,
    ).bind(regio, grens, eerder(grens, 30)),
    db.prepare('SELECT waarde FROM meta WHERE sleutel = ?1').bind(`gekoppeld_${regio}`),
  ]);
  const plekToen = new Map(toen.results.map((r) => [`${r.site_id}|${r.artikel_id}`, r.positie]));
  const lijsten = new Map();
  for (const r of plekken.results) {
    if (!lijsten.has(r.artikel_id)) lijsten.set(r.artikel_id, []);
    lijsten.get(r.artikel_id).push({
      site_id: r.site_id, beste: Number(r.beste.slice(0, 3)), beste_op: r.beste.slice(4),
      nu: r.nu ?? null, toen: plekToen.get(`${r.site_id}|${r.artikel_id}`) ?? null,
    });
  }
  // Pas daarna de verhalen erbij, op hun nummer: zo wordt het venster maar één keer gelezen
  const verhalen = await db.prepare(
    `SELECT a.id, a.titel, a.url, a.premium, a.sectie, a.uitgever, a.eerste_gezien, k.oordeel,
            e.id AS eigen_id, e.titel AS eigen_titel, e.url AS eigen_url, e.site_id AS eigen_site,
            COALESCE(e.publicatie_tijd, e.eerste_gezien) AS eigen_tijd
     FROM json_each(?2) j CROSS JOIN artikelen a ON a.id = j.value
     LEFT JOIN oordelen k ON k.artikel_id = a.id AND k.regio = ?1
     LEFT JOIN eigen_artikelen e ON e.id = k.eigen_id`,
  ).bind(regio, JSON.stringify([...lijsten.keys()])).all();
  let gekoppeldOp = null;
  try { gekoppeldOp = JSON.parse(gekoppeld.results[0]?.waarde ?? 'null'); } catch { /* blijft leeg */ }
  return json({
    regio,
    sinds: moment,
    grens,
    gekoppeld_op: gekoppeldOp,
    verhalen: verhalen.results.map((v) => ({
      id: v.id, titel: v.titel, url: v.url, premium: v.premium === 1, sectie: v.sectie, uitgever: v.uitgever,
      eerste_gezien: v.eerste_gezien, oordeel: v.oordeel ?? null,
      eigen: v.eigen_url
        ? { id: v.eigen_id, titel: v.eigen_titel, url: v.eigen_url, site_id: v.eigen_site, tijd: v.eigen_tijd } : null,
      lijsten: lijsten.get(v.id) ?? [],
    })),
  }, 200, CACHE_KOPPEN);
}
