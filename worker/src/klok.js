/**
 * De klok van de rondes: wanneer de bewaker een ronde mag starten en wanneer niet.
 *
 * Er start elk uur een ronde, dag en nacht (RONDE_UREN). In de nachtpauze, tussen de ronde van
 * middernacht en 06:00, is dat een lichte ronde: de scraper haalt dan alleen de snelle bronnen op
 * (main.py; klok.py kent dezelfde pauze). De snelle vergelijking, de reserve van GitHub en het alarm
 * voor stilstand liggen in die uren stil.
 *
 * Dit bestand heeft niets van Cloudflare nodig, zodat het los te testen is.
 */

const TIJDZONE = 'Europe/Amsterdam';
export const PAUZE_TOT_UUR = 6;          // de eerste gewone ronde van de dag start om 06:00
// De laatste gewone ronde start om 00:00. Start die iets te laat, dan is hij tot 00:30 nog gewoon.
export const PAUZE_VANAF_MINUUT = 30;
// De uren waarop een ronde start, Nederlandse tijd: alle vierentwintig. Raakt de gratis ruimte van
// de database op, dan vallen er vanzelf uren weg (remStand).
export const RONDE_UREN = new Set([
  0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23,
]);

/**
 * De rem. De database mag per dag (UTC, dus tot 01:00 of 02:00 onze tijd) een vast aantal rijen gratis
 * lezen en schrijven. Is dat op, dan weigert hij alles en is de site leeg. Daarom starten er minder
 * rondes naarmate de dag voller raakt, zodat er altijd ruimte overblijft voor de site zelf.
 *   1 vanaf 70 procent, als het gisteren 80 procent was, of als er overdag sneller gelezen wordt dan
 *     `opSchema` toelaat: 10:00 en 14:00 vallen weg. Een ronde op een even uur rekent alle omroepen door
 *     en wordt gevolgd door het taalmodel; dat kost vijf keer zoveel als een oneven uur (main.py). De
 *     ochtend, de avond en de nacht blijven elk uur
 *   2 vanaf 78 procent: een ronde om de twee uur
 *   3 vanaf 85 procent: geen rondes meer tot de nieuwe dag; de site toont de laatste lijsten
 */
const REM = [[85, 3], [78, 2], [70, 1]];
const REM_GISTEREN = 80;
export const EXTRA_UREN = new Set([10, 14]);

/** Hoeveel procent er op dit moment van de dag (UTC) gelezen mag zijn. Wie daarboven zit komt in de avond
    in de knel, en dan helpt een ronde overslaan niet meer. Loopt van 8 procent om 04:00 naar 80 om 24:00.
    Alleen voor lezen: schrijven gebeurt voor een groot deel in een keer, 's nachts en om 06:00. */
function opSchema(nu) {
  const uur = (nu % 86400000) / 3600000;
  return 8 + 72 * Math.max(0, (uur - 4) / 20);
}

/** De stand van de rem, 0 tot en met 3. `telling` is { vandaag, vorige, grens }, met in elk het
    aantal gelezen en geschreven rijen; `vorige` mag null zijn. Met `nu` telt ook mee of het op schema ligt. */
export function remStand({ vandaag, vorige, grens }, nu = null) {
  const deel = (dag) => Math.max(...['gelezen', 'geschreven'].map((w) => ((Number(dag?.[w]) || 0) / grens[w]) * 100));
  const stap = REM.find(([vanaf]) => deel(vandaag) >= vanaf)?.[1] ?? 0;
  const teSnel = nu !== null && ((Number(vandaag?.gelezen) || 0) / grens.gelezen) * 100 > opSchema(nu);
  return Math.max(stap, teSnel || deel(vorige) >= REM_GISTEREN ? 1 : 0);
}

/** Of er in dit uur een ronde hoort te starten, met de rem erbij. */
function rondeUur(uur, rem) {
  if (!RONDE_UREN.has(uur) || rem >= 3) return false;
  if (rem === 1 && EXTRA_UREN.has(uur)) return false;
  return rem < 2 || uur % 2 === 0;
}

const OPMAAK = new Intl.DateTimeFormat('en-GB', {
  timeZone: TIJDZONE, hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

/** Het uur en de minuut in Nederland, zomer en winter. */
export function nederlandseTijd(ms) {
  const delen = Object.fromEntries(OPMAAK.formatToParts(new Date(ms)).map((d) => [d.type, d.value]));
  return { uur: Number(delen.hour) % 24, minuut: Number(delen.minute) };
}

/** Waar in de nacht: dan lopen er alleen lichte rondes. */
export function inNachtpauze(ms) {
  const { uur, minuut } = nederlandseTijd(ms);
  if (uur >= PAUZE_TOT_UUR) return false;
  return uur > 0 || minuut >= PAUZE_VANAF_MINUUT;
}

/**
 * Mag de bewaker nu een ronde starten? De bewaker loopt elke tien minuten.
 *   nu            het moment, in milliseconden
 *   laatsteRonde  het moment van de laatste ronde, of null als er nog geen was
 *   startMislukt  de vorige startpoging werd door GitHub geweigerd
 *   rem           de stand van de rem (remStand)
 *
 * Vier redenen om te starten, de laatste twee nooit in de nachtpauze:
 *   op de slag    het is een uur uit RONDE_UREN en de vorige ronde is minstens 25 minuten geleden.
 *                 Zo blijven de rondes op het hele uur, ook na een ronde die met de hand gestart is
 *                 of later is ingehaald.
 *   inhalen       in de eerste veertig minuten van datzelfde uur, als de vorige ronde 70 minuten of
 *                 langer geleden is: de ronde van dit uur is gemist. Later in het uur niet meer,
 *                 dan komt de volgende ronde er al aan.
 *   herkansen     de vorige start werd geweigerd en de vorige ronde is een uur geleden.
 *   te lang       de vorige ronde is 130 minuten of langer geleden, wat de klok ook zegt.
 *                 's Nachts is een gemiste ronde niet erg: dan volgt de volgende op het hele uur.
 */
export function magStarten(nu, laatsteRonde, startMislukt = false, rem = 0) {
  if (rem >= 3) return false;
  const sinds = laatsteRonde ? (nu - laatsteRonde) / 60000 : Infinity;
  if (!inNachtpauze(nu)) {
    if (sinds >= 130) return true;
    if (startMislukt && sinds >= 58) return true;
  }
  const { uur, minuut } = nederlandseTijd(nu);
  if (!rondeUur(uur, rem)) return false;
  if (minuut < 10) return sinds >= 25;
  return minuut < 40 && sinds >= 70;
}

export const EXTRA_MAX_PER_DAG = 6;
const EXTRA_REGIOS_MAX = 3;

/**
 * Een extra ronde om half, bij groot nieuws in een regio (main.py meldt dat aan het eind van een ronde).
 * Geeft de regio's, of null. `groot` is { op, regios, dag, aantal }. Alleen op de slag van half: dan is de
 * gewone ronde klaar en zit de volgende niet in de weg. Nooit met de rem erop of in de nacht, en hooguit
 * EXTRA_MAX_PER_DAG keer per dag (UTC).
 */
export function extraRonde(nu, groot, rem = 0) {
  if (!groot?.op || !Array.isArray(groot.regios) || groot.regios.length === 0) return null;
  const { minuut } = nederlandseTijd(nu);
  const sinds = (nu - Date.parse(groot.op)) / 60000;
  if (rem > 0 || inNachtpauze(nu) || minuut < 30 || minuut >= 35 || !(sinds >= 0 && sinds < 32)) return null;
  const vandaag = groot.dag === new Date(nu).toISOString().slice(0, 10) ? Number(groot.aantal) || 0 : 0;
  return vandaag < EXTRA_MAX_PER_DAG ? groot.regios.slice(0, EXTRA_REGIOS_MAX) : null;
}

/** De rem zoals die morgen begint, met de telling van vandaag als gisteren. */
export const remMorgen = ({ vandaag, grens }) => remStand({ vandaag: null, vorige: vandaag, grens });

/** Het eerstvolgende uur waarop een ronde start, in milliseconden. `rem` geldt tot de nieuwe dag (UTC),
    `morgen` daarna. */
export function volgendeRonde(nu, rem = 0, morgen = 0) {
  const tien = 600000;
  const nieuweDag = (Math.floor(nu / 86400000) + 1) * 86400000;      // dan begint de telling opnieuw (UTC)
  let t = Math.floor(nu / tien) * tien + tien;
  for (let i = 0; i < 300; i += 1, t += tien) {
    const { uur, minuut } = nederlandseTijd(t);
    if (rondeUur(uur, t < nieuweDag ? rem : morgen) && minuut < 10) return t;
  }
  return null;
}

/** Het laatste uur, minstens `terug` minuten geleden, waarop een ronde hoorde te starten; null als dat er in
    een etmaal niet was. */
function vorigeStart(nu, terug, rem, gisteren) {
  const tien = 600000;
  const dezeDag = Math.floor(nu / 86400000) * 86400000;
  let t = Math.floor((nu - terug * 60000) / tien) * tien;
  for (let i = 0; i < 144; i += 1, t -= tien) {
    const { uur, minuut } = nederlandseTijd(t);
    if (rondeUur(uur, t >= dezeDag ? rem : gisteren) && minuut < 10) return t;
  }
  return null;
}

const STIL_NA_MINUTEN = 135;             // twee rondes gemist, of een gat dat langer is dan om de twee uur
const RONDE_KLAAR_NA_MINUTEN = 35;       // zo lang na het hele uur mag een ronde nog bezig zijn

/**
 * Ligt het verversen stil? Voor de melding op de site. `laatsteRonde` is de laatste ronde die af kwam.
 *   'ruimte'   de rem slaat rondes over; `volgende` is de eerste die weer hoort te starten. Is dat moment
 *              al geweest, dan is die ronde nu bezig.
 *   'storing'  er hoorde een ronde te komen en die kwam niet; `volgende` is de volgende poging.
 * Een gat van twee uur telt niet: dat is het gewone ritme van stap 1 en 2 van de rem.
 */
export function stilstand(nu, laatsteRonde, { rem = 0, gisteren = 0, morgen = 0 } = {}) {
  const niets = { reden: null, volgende: null };
  if (!laatsteRonde) return niets;
  const volgende = volgendeRonde(nu, rem, morgen);
  const gemist = vorigeStart(nu, RONDE_KLAAR_NA_MINUTEN, rem, gisteren);
  if (gemist && gemist > laatsteRonde) {
    return (nu - laatsteRonde) / 60000 >= STIL_NA_MINUTEN ? { reden: 'storing', volgende } : niets;
  }
  const net = vorigeStart(nu, 0, rem, gisteren);
  const eerst = net && net > laatsteRonde ? net : volgende;
  return eerst && (eerst - laatsteRonde) / 60000 >= STIL_NA_MINUTEN ? { reden: 'ruimte', volgende: eerst } : niets;
}
