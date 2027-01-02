/**
 * Het alarm: wat is er nu mis en wat moet er gemeld worden.
 *
 * De Worker kijkt elke tien minuten (bewaakAlarm in index.js) en houdt bij welke problemen open
 * staan. Een melding gaat als e-mail van GitHub: de workflow bewaking.yml vraagt de Worker wat er
 * te melden is en mislukt met opzet als er iets is. GitHub mailt een mislukte run naar de
 * eigenaar van de repo. Zo staat er nergens een e-mailadres in de code.
 *
 * Dit bestand rekent alleen. Lezen en schrijven gebeurt in index.js, zodat dit los te testen is.
 */
import { inNachtpauze, nederlandseTijd, PAUZE_TOT_UUR } from './klok.js';

const MINUUT = 60000;
const UUR = 3600000;

// Buiten de nachtpauze hoort er elk uur een ronde te zijn. De bewaker haalt een
// gemiste ronde zelf in, uiterlijk als de vorige 130 minuten geleden is; pas als ook dat niets
// oplevert is het een storing.
export const STIL_MINUTEN = 165;
// De eerste gewone ronde van de dag start om 06:00. Tot dan telt de stilte van de nacht niet mee.
const OCHTEND_SPELING_MINUTEN = 70;
// Een ronde zegt alleen iets over nu als hij kort geleden liep
const VERS_UREN = 6;
// Een ronde stopt hard bij 600 seconden; vanaf hier slaat hij bijna bronnen over
const DUUR_GRENS_SECONDEN = 540;
const DATABASE_GRENS_PROCENT = 80;
// Cloudflare geeft gratis 5 miljoen gelezen en 100.000 geschreven rijen per dag (UTC). Is een van
// de twee op, dan weigert de database de rest van die dag alles: de site is dan leeg en elke
// ronde mislukt. Vanaf hier waarschuwen.
const RIJEN_GRENS_PROCENT = 80;
// Een storing van het taalmodel lost zich vaak vanzelf op; de site werkt dan door op de regels
const TAALMODEL_STIL_UREN = 12;
// Onze eigen artikelen. Zoveel rondes achter elkaar niets te lezen op een eigen site is een storing.
const EIGEN_MIS_RONDES = 3;
// Zo lang niets nieuws van een eigen site, terwijl er wel gelezen wordt. Gemeten in het archief van 9
// tot en met 27 december 2026: het langste gat was 18 uur (Zeeland, kerstavond), bij Den Haag FM 22.
const EIGEN_NIEUW_UREN = 24;
const EIGEN_NIEUW_UITZONDERING = { denhaagfm_nl: 48 };
// De snelle vergelijking loopt elke vijf minuten: een uur niets, of een regio 18 keer mis (anderhalf uur)
const SNEL_STIL_MINUTEN = 60;
const SNEL_MIS_KEREN = 18;
// Het taalmodel tussendoor: zo vaak gestart zonder dat het zijn werk afmaakte, over minstens zoveel uur
const SNELMODEL_STARTS = 3;
const SNELMODEL_UREN = 2;

// Hoe vaak een probleem dat blijft opnieuw wordt gemeld, in uren
const HERHAAL_UREN = {
  stil: 6, start: 6, bronnen: 12, uitgever: 12, groot: 24, archief: 24, duur: 24, database: 24,
  gelezen: 12, geschreven: 12, taalmodel: 72,
  eigen: 24, eigennieuw: 24, snel: 12, snelregio: 24, snelmodel: 24,
};
// Zo lang onthoudt het alarm dat een opgelost probleem al gemeld was. Komt het binnen die tijd
// terug, dan komt er niet meteen weer een mail.
const ONTHOUD_UREN = 24;

const DATUM = new Intl.DateTimeFormat('nl-NL', {
  timeZone: 'Europe/Amsterdam', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
  hourCycle: 'h23',
});
const DAG = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Europe/Amsterdam', year: 'numeric', month: '2-digit', day: '2-digit',
});

/** Eén regel zonder stuurtekens, afgekapt. Alles wat in een melding komt gaat hier doorheen. */
export function plat(waarde, max = 200) {
  const s = String(waarde ?? '').replace(/[\u0000-\u001f\u007f]+/g, ' ').replace(/\s+/g, ' ').trim();
  return s.length > max ? `${s.slice(0, max - 1).trimEnd()}…` : s;
}

const nlDag = (ms) => DAG.format(new Date(ms));

/** "10:02" voor vandaag, "22 dec 10:02" voor een andere dag. */
export function tijdTekst(ms, nu) {
  const d = Object.fromEntries(DATUM.formatToParts(new Date(ms)).map((p) => [p.type, p.value]));
  const klok = `${d.hour}:${d.minute}`;
  return nlDag(ms) === nlDag(nu) ? klok : `${d.day} ${String(d.month).replace('.', '')} ${klok}`;
}

function gastheer(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return null;
  }
}

const opsomming = (namen, max = 5) => {
  const eerste = namen.slice(0, max).map((n) => plat(n, 60));
  return namen.length > max ? `${eerste.join(', ')} en ${namen.length - max} andere` : eerste.join(', ');
};

/**
 * Welke problemen er op dit moment zijn. Elk probleem is { sleutel, kop, tekst }.
 *
 * stand:
 *   laatsteRonde    begin van de laatste ronde waarvan iets is binnengekomen (ms) of null
 *   rondes          de laatste twee afgeronde rondes, nieuwste eerst:
 *                   { ronde, duur_seconden, metingen: [{ naam, scrape_url, succes, foutmelding }] }
 *   groot           de bronnen die elke ronde meegaan: { naam, laatste_poging, laatste_tijdstip }
 *   start           wat de bewaker over het starten van rondes bijhoudt, of null
 *   startIngesteld  of de bewaker rondes kan starten (START_TOKEN gezet)
 *   archief         wat de scraper over het archief meldde, of null
 *   databaseProcent hoe vol de gratis database is, of null
 *   rijen           { gelezen: { vandaag, vorige, grens }, geschreven: { ... } }: de telling van
 *                   vandaag en van de laatste hele dag (dagen in UTC), of null
 *   taalmodel       { mis_sinds, fout } van de stap met het taalmodel, of null
 *   eigen           { ronde, sites: { site_id: { naam, mis, nieuw } } }: per eigen site hoeveel rondes
 *                   er achter elkaar niets te lezen was en wanneer er iets nieuws bij kwam, of null
 *   snel            { op, mis: { regio: { naam, n, reden } } } van de snelle vergelijking, of null als
 *                   die nog nooit liep of uit staat (JL_SNEL)
 *   snelmodel       { starts, sinds }: starts van het taalmodel tussendoor sinds het laatst lukte, of null
 *   bewaarDagen     hoeveel dagen de database bewaart
 *   rem             de stand van de rem (remStand in klok.js), 0 tot en met 3
 */
export function problemen(stand, nu) {
  const lijst = [];
  const vers = (tekst) => Boolean(tekst) && nu - Date.parse(tekst) < VERS_UREN * UUR;
  const start = stand.start ?? null;
  const rondes = (stand.rondes ?? []).filter((r) => vers(r.ronde));

  // 1. Er komt geen ronde meer binnen. Staan de rondes stil door de rem, dan zegt punt 9 dat al.
  if (!inNachtpauze(nu) && !(stand.rem >= 3)) {
    const { uur, minuut } = nederlandseTijd(nu);
    let vanaf = stand.laatsteRonde ?? 0;
    if (uur >= PAUZE_TOT_UUR) {
      const zesUur = nu - ((uur - PAUZE_TOT_UUR) * 60 + minuut) * MINUUT;
      vanaf = Math.max(vanaf, zesUur - OCHTEND_SPELING_MINUTEN * MINUUT);
    }
    if ((nu - vanaf) / MINUUT >= STIL_MINUTEN) {
      const laatste = stand.laatsteRonde;
      let oorzaak = ' Kijk bij Actions op GitHub of de run Scrapen is mislukt.';
      if (!stand.startIngesteld) {
        oorzaak = ' Cloudflare start geen rondes, omdat het secret START_TOKEN niet is gezet. Alleen het schema van GitHub is over en dat slaat veel over.';
      } else if (start && start.gelukt === false && start.fout) {
        oorzaak = ` Cloudflare kon geen ronde starten: ${plat(start.fout, 240)}`;
      } else if (start?.tijd && (!laatste || Date.parse(start.tijd) > laatste)) {
        oorzaak = ` Cloudflare startte om ${tijdTekst(Date.parse(start.tijd), nu)} een ronde, maar die kwam niet binnen. Kijk bij Actions op GitHub of de run Scrapen is mislukt.`;
      }
      lijst.push({
        sleutel: 'stil',
        kop: laatste ? `Geen ronde sinds ${tijdTekst(laatste, nu)}` : 'Er is nog geen ronde binnengekomen',
        tekst: `Er hoort elk uur een ronde te zijn, en een gemiste ronde haalt de bewaker zelf in. Dat is nu niet gelukt.${oorzaak}`,
      });
    }
  }

  // 2. GitHub weigert het starten. Eén keer kan toeval zijn; een geweigerde sleutel niet.
  //    Niet in de nachtpauze: een gemiste lichte ronde is het wakker maken niet waard.
  if (!inNachtpauze(nu) && stand.startIngesteld && start && start.gelukt === false
      && ((start.reeks ?? 0) >= 2 || /\b40[134]\b/.test(String(start.fout ?? '')))) {
    const gelukt = start.laatst_gelukt ? Date.parse(start.laatst_gelukt) : null;
    lijst.push({
      sleutel: 'start',
      kop: 'Cloudflare kan geen ronde starten',
      tekst: `${plat(start.fout, 240)} ${gelukt ? `De laatste start die lukte was ${tijdTekst(gelukt, nu)}.` : 'Er is nog geen start gelukt.'} Zie HANDLEIDING.md, Rondes laten starten door Cloudflare.`,
    });
  }

  // 3. Veel bronnen gaven een storing in de laatste ronde. "Geen lijst op de pagina" telt niet mee.
  const laatsteRonde = rondes[0];
  if (laatsteRonde) {
    const metingen = laatsteRonde.metingen ?? [];
    const storing = metingen.filter((m) => !m.succes && !/^Niets gevonden/.test(String(m.foutmelding ?? '')));
    if (metingen.length >= 20 && storing.length >= Math.max(10, metingen.length * 0.2)) {
      lijst.push({
        sleutel: 'bronnen',
        kop: `${storing.length} van de ${metingen.length} bronnen mislukten in de ronde van ${tijdTekst(Date.parse(laatsteRonde.ronde), nu)}`,
        tekst: `Onder meer: ${opsomming(storing.map((m) => m.naam))}. Op het statusscherm staat per bron wat er misging.`,
      });
    }
    // 7. De ronde raakt aan zijn grens
    if (Number(laatsteRonde.duur_seconden) >= DUUR_GRENS_SECONDEN) {
      const s = Math.round(Number(laatsteRonde.duur_seconden));
      lijst.push({
        sleutel: 'duur',
        kop: `De ronde van ${tijdTekst(Date.parse(laatsteRonde.ronde), nu)} duurde ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} minuten`,
        tekst: 'Bij tien minuten stopt een ronde met nieuwe bronnen en slaat hij de rest over. Er zijn te veel of te trage bronnen voor één ronde.',
      });
    }
  }

  // 4. Eén site levert bijna niets meer, twee rondes achter elkaar: de opmaak is veranderd of de
  //    site weigert de scraper. Hier telt "geen lijst" wel mee, want zo ziet een andere opmaak eruit.
  if (rondes.length >= 2) {
    const perSite = new Map();
    for (const r of rondes) {
      for (const m of r.metingen ?? []) {
        const naam = gastheer(m.scrape_url);
        if (!naam) continue;
        const t = perSite.get(naam) ?? { totaal: 0, niets: 0 };
        t.totaal += 1;
        if (!m.succes) t.niets += 1;
        perSite.set(naam, t);
      }
    }
    for (const [naam, t] of [...perSite].sort((a, b) => a[0].localeCompare(b[0]))) {
      if (t.totaal >= 10 && t.niets / t.totaal >= 0.8) {
        lijst.push({
          sleutel: `uitgever:${plat(naam, 80)}`,
          kop: `${plat(naam, 60)} levert bijna niets meer`,
          tekst: `In de laatste twee rondes gaven ${t.niets} van de ${t.totaal} bronnen van ${plat(naam, 60)} geen lijst. Mogelijk is de opmaak van de site veranderd of weigert de site de scraper.`,
        });
      }
    }
  }

  // 5. Een bron die elke ronde meegaat (een eigen site of een grote stad) levert al een dag niets
  const stilleBronnen = (stand.groot ?? []).filter((b) => vers(b.laatste_poging) && b.laatste_tijdstip
    && nu - Date.parse(b.laatste_tijdstip) >= 24 * UUR);
  if (stilleBronnen.length) {
    lijst.push({
      sleutel: 'groot',
      kop: stilleBronnen.length === 1
        ? `${plat(stilleBronnen[0].naam, 60)} levert al een dag geen lijst`
        : `${stilleBronnen.length} grote bronnen leveren al een dag geen lijst`,
      tekst: `${opsomming(stilleBronnen.map((b) => b.naam), 8)}. Deze bronnen gaan elke ronde mee en worden wel geprobeerd. Op het statusscherm staat per bron de laatste melding.`,
    });
  }

  // 6. Het archief loopt achter en de scraper meldt waarom
  const archief = stand.archief ?? null;
  if (archief?.fout) {
    const achter = archief.laatste_dag
      ? Math.round((Date.parse(nlDag(nu)) - Date.parse(archief.laatste_dag)) / (24 * UUR)) : Infinity;
    if (achter >= 2) {
      lijst.push({
        sleutel: 'archief',
        kop: 'Het archief wordt niet weggeschreven',
        tekst: `Laatste dag in het archief: ${archief.laatste_dag ? plat(archief.laatste_dag, 12) : 'nog geen'}. Melding van de scraper: ${plat(archief.fout, 300)} De database bewaart ${stand.bewaarDagen ?? 30} dagen, dus er is tijd om dit te herstellen zonder een dag te missen.`,
      });
    }
  }

  // 8. De gratis database raakt vol
  if (Number(stand.databaseProcent) >= DATABASE_GRENS_PROCENT) {
    lijst.push({
      sleutel: 'database',
      kop: `De database is voor ${Math.round(Number(stand.databaseProcent))} procent vol`,
      tekst: 'Boven de gratis grens van Cloudflare slaat de Worker niets meer op. Bewaar minder dagen (de variabele BEWAAR_DAGEN) of neem een betaald abonnement.',
    });
  }

  // 9. Het aantal gelezen of geschreven rijen komt in de buurt van wat Cloudflare gratis per dag
  //    toelaat. Vandaag telt zodra de grens in zicht is; de laatste hele dag telt mee zolang
  //    vandaag nog loopt, want een dag die bijna vol was wordt dat morgen weer.
  for (const wat of ['gelezen', 'geschreven']) {
    const t = stand.rijen?.[wat] ?? null;
    if (!t || !(Number(t.grens) > 0)) continue;
    const vandaag = Number(t.vandaag) || 0;
    const vorige = Number(t.vorige) || 0;
    const hoogste = Math.max(vandaag, vorige);
    if ((hoogste / Number(t.grens)) * 100 < RIJEN_GRENS_PROCENT) continue;
    const getal = (n) => Math.round(n).toLocaleString('nl-NL');
    lijst.push({
      sleutel: wat,
      kop: `${vandaag >= vorige ? 'Vandaag' : 'Gisteren'} ${getal(hoogste)} van de ${getal(Number(t.grens))} gratis rijen ${wat}`,
      tekst: 'De scraper remt vanzelf: vanaf 70 procent, of eerder als het overdag te hard gaat, vallen de rondes van 10:00 en 14:00 weg, vanaf 78 procent loopt er een ronde om de twee uur, en vanaf 85 procent stopt hij tot de telling om 01:00 opnieuw begint (in de zomer 02:00). De site blijft dan werken met de laatste lijsten. Op het statusscherm staat onder Rondes wie het meest leest en schrijft. Komt dit vaker voor, haal dan een omroep uit VAAKST in bronnen.py, zet met JL_UIT een deel van de bronnen uit of neem het betaalde abonnement van Cloudflare (5 dollar per maand).',
    });
  }

  // 10. Het taalmodel antwoordt al een halve dag niet
  const model = stand.taalmodel ?? null;
  if (model?.mis_sinds && nu - Date.parse(model.mis_sinds) >= TAALMODEL_STIL_UREN * UUR) {
    lijst.push({
      sleutel: 'taalmodel',
      kop: `Het taalmodel antwoordt niet sinds ${tijdTekst(Date.parse(model.mis_sinds), nu)}`,
      tekst: `"Hebben we" gaat zolang op de vergelijking op woorden. Kijk op GitHub onder Actions, Taalmodel (melding: ${plat(model.fout, 40)}).`,
    });
  }

  // 11. Onze eigen artikelen komen niet binnen: dan klopt "Hebben we" niet meer. Komen er helemaal geen
  //     rondes, dan staat dat hierboven al.
  const eigen = vers(stand.eigen?.ronde) ? stand.eigen : null;
  const sites = Object.entries(eigen?.sites ?? {});
  const leeg = sites.filter(([, s]) => s.mis >= EIGEN_MIS_RONDES);
  const gevolg = 'Nieuwe verhalen krijgen zolang geen "Hebben we". In het logboek van de run Scrapen staat wat er misging.';
  if (leeg.length > 3) {
    lijst.push({          // dan ligt het aan ons en niet aan één site: één melding
      sleutel: 'eigen',
      kop: `Onze artikelen van ${leeg.length} sites komen niet binnen`,
      tekst: `Al minstens ${EIGEN_MIS_RONDES} rondes achter elkaar was er niets te lezen op ${opsomming(leeg.map(([, s]) => s.naam), 15)}. ${gevolg}`,
    });
  }
  for (const [siteId, s] of sites) {
    const naam = plat(s.naam, 60);
    const grens = EIGEN_NIEUW_UITZONDERING[siteId] ?? EIGEN_NIEUW_UREN;
    if (s.mis >= EIGEN_MIS_RONDES) {
      if (leeg.length <= 3) {
        lijst.push({
          sleutel: `eigen:${siteId}`,
          kop: `Onze artikelen van ${naam} komen niet binnen`,
          tekst: `Al ${s.mis} rondes achter elkaar was er op ${naam} niets te lezen. Mogelijk is de site of de feed veranderd. ${gevolg}`,
        });
      }
    } else if (Date.parse(eigen.ronde) - Date.parse(s.nieuw) >= grens * UUR) {
      lijst.push({
        sleutel: `eigennieuw:${siteId}`,
        kop: `Al meer dan ${grens} uur geen nieuw artikel van ${naam}`,
        tekst: `De site wordt wel gelezen, maar het laatste nieuwe artikel kwam ${tijdTekst(Date.parse(s.nieuw), nu)} binnen. Staat er op ${naam} zelf wel iets nieuws, dan leest de scraper een verouderde feed of pagina.`,
      });
    }
  }

  // 12. De snelle vergelijking (snel.py) loopt niet, of slaat een regio over. Niet als er ook geen
  //     rondes zijn: zonder ronde heeft hij niets om mee te vergelijken.
  if (stand.snel?.op && !inNachtpauze(nu) && !(stand.rem >= 3) && !lijst.some((p) => p.sleutel === 'stil')) {
    const { uur, minuut } = nederlandseTijd(nu);
    // 's Nachts loopt hij niet; 's ochtends telt de stilte vanaf 06:00
    const zesUur = uur >= PAUZE_TOT_UUR ? nu - ((uur - PAUZE_TOT_UUR) * 60 + minuut) * MINUUT : 0;
    const laatst = Date.parse(stand.snel.op);
    if (nu - Math.max(laatst, zesUur) >= SNEL_STIL_MINUTEN * MINUUT) {
      lijst.push({
        sleutel: 'snel',
        kop: `Het snelle vinkje "Hebben we" staat stil sinds ${tijdTekst(laatst, nu)}`,
        tekst: 'Het hoort elke vijf minuten te lopen. Vinkjes komen er nu pas bij een ronde bij. Kijk op GitHub onder Actions, Snel hebben we.',
      });
    } else {
      const mis = Object.values(stand.snel.mis ?? {}).filter((r) => r.n >= SNEL_MIS_KEREN);
      if (mis.length) {
        lijst.push({
          sleutel: 'snelregio',
          kop: `Het snelle vinkje "Hebben we" werkt niet bij ${opsomming(mis.map((r) => r.naam), 3)}`,
          tekst: `${mis.map((r) => `${plat(r.naam, 60)}: ${plat(r.reden, 120)}`).join('. ')}. Dat is al minstens anderhalf uur zo. Vinkjes komen er daar pas bij een ronde bij.`,
        });
      }
    }
  }

  // 13. Het taalmodel tussendoor start wel, maar maakt zijn werk niet af
  const tussendoor = stand.snelmodel ?? null;
  if (tussendoor?.starts >= SNELMODEL_STARTS && nu - Date.parse(tussendoor.sinds) >= SNELMODEL_UREN * UUR) {
    lijst.push({
      sleutel: 'snelmodel',
      kop: `Het taalmodel tussen twee rondes mislukt sinds ${tijdTekst(Date.parse(tussendoor.sinds), nu)}`,
      tekst: `Het is ${tussendoor.starts} keer gestart en maakte zijn werk geen enkele keer af. Verhalen die op een nieuw artikel van ons lijken krijgen hun vinkje pas na een ronde. Kijk op GitHub onder Actions, Snel hebben we, bij de stap model.`,
    });
  }

  return lijst;
}

/**
 * Legt de problemen van nu naast wat er al open stond.
 *   vorig   wat er bewaard is: { open: { sleutel: { kop, tekst, sinds, gemeld } }, dicht: { sleutel: gemeld } }
 * Geeft terug wat er nu open staat, wat er gemeld moet worden en of de lijst veranderd is.
 */
export function werkBij(vorig, lijst, nu) {
  const oud = vorig?.open ?? {};
  const dichtWas = vorig?.dicht ?? {};
  const iso = new Date(nu).toISOString().replace(/\.\d{3}Z$/, 'Z');
  const open = {};
  const melden = [];
  for (const p of lijst) {
    const was = oud[p.sleutel];
    const gemeld = was?.gemeld ?? dichtWas[p.sleutel] ?? null;
    open[p.sleutel] = { kop: p.kop, tekst: p.tekst, sinds: was?.sinds ?? iso, gemeld };
    const herhaal = (HERHAAL_UREN[p.sleutel.split(':')[0]] ?? 12) * UUR;
    if (!gemeld || nu - Date.parse(gemeld) >= herhaal) melden.push(p.sleutel);
  }
  // Wat opgelost is en al gemeld was, wordt nog een dag onthouden
  const dicht = {};
  for (const [sleutel, gemeld] of Object.entries(dichtWas)) {
    if (!open[sleutel] && gemeld && nu - Date.parse(gemeld) < ONTHOUD_UREN * UUR) dicht[sleutel] = gemeld;
  }
  for (const [sleutel, was] of Object.entries(oud)) {
    if (!open[sleutel] && was.gemeld && nu - Date.parse(was.gemeld) < ONTHOUD_UREN * UUR) dicht[sleutel] = was.gemeld;
  }
  const namen = (o) => JSON.stringify(Object.keys(o).sort());
  return { open, dicht, melden, veranderd: namen(open) !== namen(oud) };
}

/** De kop en de tekst van één melding, voor de mail. Leeg als er niets te melden is. */
export function opmaak(open, melden) {
  if (!melden.length) return { kop: '', tekst: '' };
  const kop = melden.length === 1
    ? open[melden[0]].kop : `${melden.length} meldingen: ${open[melden[0]].kop}`;
  const stukken = melden.map((s) => `${open[s].kop}\n${open[s].tekst}`);
  const al = Object.keys(open).filter((s) => !melden.includes(s));
  if (al.length) stukken.push(`Stond al open en is eerder gemeld: ${al.map((s) => open[s].kop).join('; ')}.`);
  stukken.push('Meer staat op journalytics.nl onder Status.');
  return { kop: plat(kop, 110), tekst: stukken.join('\n\n') };
}
