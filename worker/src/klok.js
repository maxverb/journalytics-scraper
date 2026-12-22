/**
 * De klok van de rondes: wanneer de bewaker een ronde mag starten en wanneer niet.
 *
 * Een ronde start op elk even uur, Nederlandse tijd: de eerste van de dag om 06:00, de laatste
 * om 00:00. Daartussen, in de nachtpauze, start er niets. klok.py in de scraper kent dezelfde
 * pauze, voor de reserve van GitHub.
 *
 * Dit bestand heeft niets van Cloudflare nodig, zodat het los te testen is.
 */

const TIJDZONE = 'Europe/Amsterdam';
export const PAUZE_TOT_UUR = 6;          // de eerste ronde van de dag start om 06:00
// De laatste ronde start om 00:00. Start die iets te laat, dan mag hij tot 00:30 nog.
export const PAUZE_VANAF_MINUUT = 30;
export const RONDE_MINUTEN = 120;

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
 *   op de slag    het is een even uur en de vorige ronde is minstens een uur geleden. Zo
 *                 blijven de rondes op de even uren, ook na een ronde die met de hand gestart is
 *                 of later is ingehaald.
 *   inhalen       later in datzelfde even uur, als de vorige ronde 150 minuten of langer geleden
 *                 is: de ronde van dit uur is gemist.
 *   herkansen     de vorige start werd geweigerd en de vorige ronde is twee uur geleden.
 *   te lang       de vorige ronde is 190 minuten of langer geleden, wat de klok ook zegt.
 */
export function magStarten(nu, laatsteRonde, startMislukt = false) {
  if (inNachtpauze(nu)) return false;
  const sinds = laatsteRonde ? (nu - laatsteRonde) / 60000 : Infinity;
  if (sinds >= 190) return true;
  if (startMislukt && sinds >= RONDE_MINUTEN - 2) return true;
  const { uur, minuut } = nederlandseTijd(nu);
  if (uur % 2 !== 0) return false;
  return sinds >= (minuut < 10 ? 60 : 150);
}

/** Het eerstvolgende even uur buiten de nachtpauze, in milliseconden. Voor het statusscherm. */
export function volgendeRonde(nu) {
  const tien = 600000;
  let t = Math.floor(nu / tien) * tien + tien;
  for (let i = 0; i < 300; i += 1, t += tien) {
    const { uur, minuut } = nederlandseTijd(t);
    if (uur % 2 === 0 && minuut < 10 && !inNachtpauze(t)) return t;
  }
  return null;
}
