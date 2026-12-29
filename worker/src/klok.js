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
 *   1 vanaf 70 procent, of als het gisteren 80 procent was: de extra uren vallen weg
 *   2 vanaf 78 procent: een ronde om de twee uur
 *   3 vanaf 85 procent: geen rondes meer tot de nieuwe dag; de site toont de laatste lijsten
 */
const REM = [[85, 3], [78, 2], [70, 1]];
const REM_GISTEREN = 80;
export const EXTRA_UREN = new Set([1, 2, 3, 4, 5, 19, 21, 23]);

/** De stand van de rem, 0 tot en met 3. `telling` is { vandaag, vorige, grens }, met in elk het
    aantal gelezen en geschreven rijen; `vorige` mag null zijn. */
export function remStand({ vandaag, vorige, grens }) {
  const deel = (dag) => Math.max(...['gelezen', 'geschreven'].map((w) => ((Number(dag?.[w]) || 0) / grens[w]) * 100));
  const nu = REM.find(([vanaf]) => deel(vandaag) >= vanaf)?.[1] ?? 0;
  return Math.max(nu, deel(vorige) >= REM_GISTEREN ? 1 : 0);
}

/** Of er in dit uur een ronde hoort te starten, met de rem erbij. */
function rondeUur(uur, rem) {
  if (!RONDE_UREN.has(uur) || rem >= 3) return false;
  if (rem >= 1 && EXTRA_UREN.has(uur)) return false;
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

/** Het eerstvolgende uur waarop een ronde start, in milliseconden. Voor het statusscherm. */
export function volgendeRonde(nu, rem = 0) {
  const tien = 600000;
  const nieuweDag = (Math.floor(nu / 86400000) + 1) * 86400000;      // dan begint de telling opnieuw (UTC)
  let t = Math.floor(nu / tien) * tien + tien;
  for (let i = 0; i < 300; i += 1, t += tien) {
    const { uur, minuut } = nederlandseTijd(t);
    if (rondeUur(uur, t < nieuweDag ? rem : 0) && minuut < 10) return t;
  }
  return null;
}
