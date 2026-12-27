/**
 * De klok van de rondes: wanneer de bewaker een ronde mag starten en wanneer niet.
 *
 * Overdag start er elk uur een ronde, van 06:00 tot en met 18:00 Nederlandse tijd, en 's avonds om
 * 20:00, 22:00 en 00:00 (RONDE_UREN). Daarna, in de nachtpauze, start er niets. klok.py in de scraper kent dezelfde
 * pauze, voor de reserve van GitHub.
 *
 * Dit bestand heeft niets van Cloudflare nodig, zodat het los te testen is.
 */

const TIJDZONE = 'Europe/Amsterdam';
export const PAUZE_TOT_UUR = 6;          // de eerste ronde van de dag start om 06:00
// De laatste ronde start om 00:00. Start die iets te laat, dan mag hij tot 00:30 nog.
export const PAUZE_VANAF_MINUUT = 30;
// De uren waarop een ronde start. Zestien rondes per dag: overdag elk uur, 's avonds om de twee uur.
export const RONDE_UREN = new Set([6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20, 22, 0]);

const OPMAAK = new Intl.DateTimeFormat('en-GB', {
  timeZone: TIJDZONE, hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

/** Het uur en de minuut in Nederland, zomer en winter. */
export function nederlandseTijd(ms) {
  const delen = Object.fromEntries(OPMAAK.formatToParts(new Date(ms)).map((d) => [d.type, d.value]));
  return { uur: Number(delen.hour) % 24, minuut: Number(delen.minute) };
}

/** Waar als er op dit moment geen ronde hoort te starten. */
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
 *
 * Vier redenen om te starten, nooit in de nachtpauze:
 *   op de slag    het is een uur uit RONDE_UREN en de vorige ronde is minstens 25 minuten geleden.
 *                 Zo blijven de rondes op het hele uur, ook na een ronde die met de hand gestart is
 *                 of later is ingehaald.
 *   inhalen       in de eerste veertig minuten van datzelfde uur, als de vorige ronde 70 minuten of
 *                 langer geleden is: de ronde van dit uur is gemist. Later in het uur niet meer,
 *                 dan komt de volgende ronde er al aan.
 *   herkansen     de vorige start werd geweigerd en de vorige ronde is een uur geleden.
 *   te lang       de vorige ronde is 130 minuten of langer geleden, wat de klok ook zegt.
 */
export function magStarten(nu, laatsteRonde, startMislukt = false) {
  if (inNachtpauze(nu)) return false;
  const sinds = laatsteRonde ? (nu - laatsteRonde) / 60000 : Infinity;
  if (sinds >= 130) return true;
  if (startMislukt && sinds >= 58) return true;
  const { uur, minuut } = nederlandseTijd(nu);
  if (!RONDE_UREN.has(uur)) return false;
  if (minuut < 10) return sinds >= 25;
  return minuut < 40 && sinds >= 70;
}

/** Het eerstvolgende uur waarop een ronde start, in milliseconden. Voor het statusscherm. */
export function volgendeRonde(nu) {
  const tien = 600000;
  let t = Math.floor(nu / tien) * tien + tien;
  for (let i = 0; i < 300; i += 1, t += tien) {
    const { uur, minuut } = nederlandseTijd(t);
    if (RONDE_UREN.has(uur) && minuut < 10 && !inNachtpauze(t)) return t;
  }
  return null;
}
