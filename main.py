"""Journalytics-scraper: de meest-gelezen-lijsten van de concurrenten van Omroep West, Rijnmond,
RTV Utrecht, Omroep Gelderland, Omroep Flevoland en RTV Oost.

Draait overdag elk uur en 's avonds om de twee uur op GitHub Actions. Er zijn drie niveaus (zie bronnen.py): de eigen sites en
de grootste concurrenten gaan elke ronde mee, de andere AD-pagina's, indebuurt en de lokale
omroepen minstens drie keer per dag, de huis-aan-huisbladen en online titels minstens één keer
per dag. Een ronde vult zijn tijd met wat het langst wacht, dus een gemiste ronde wordt vanzelf
ingehaald en als de bronnen sneller gaan komen ze vaker langs.

Instellingen (omgevingsvariabelen):
  JL_WORKER_URL, JL_INGEST_TOKEN   waar de resultaten heen gaan; zonder deze twee: droogloop
  JL_ALLES=1                       alle bronnen in één ronde (voor een testrun)
  JL_ALLEEN=ad_delft,wos_nl        alleen deze bronnen (dan geen "wat wij missen")
  JL_MAX_SECONDEN=600              stop met nieuwe bronnen na zoveel seconden (harde grens)
  JL_DOEL_SECONDEN=400             na zoveel seconden gaan alleen de snelle bronnen nog mee; de rest
                                   wacht op de volgende ronde. Houdt een gewone ronde onder de vier
                                   minuten die GitHub voor een besloten repo in rekening brengt:
                                   opstarten kost ongeveer 15 seconden en het werk na de bronnen
                                   20 tot 35. 0 = geen doel.
  JL_AANLEIDING=schedule           gezet door de workflow: een run uit GitHubs eigen schema is de
                                   reserve en slaat over zolang de laatste ronde korter geleden is
                                   dan JL_RESERVE_MINUTEN
  JL_RESERVE_MINUTEN=135           Cloudflare start een ronde hooguit 130 minuten na de vorige; pas
                                   daarna mag de reserve inspringen
  JL_ZONDER_MISSEN=1               sla "wat wij missen" over (eigen artikelen en koppelen)
  JL_UIT=dpg,ad_delft              bronnen die uit staan: een concern, de naam van een concern of
                                   een site_id, gescheiden door komma's (zie uitgezet in bronnen.py)
  JL_TAALMODEL=west,rijnmond       regio's waar het taalmodel meekijkt bij "wat wij missen"; 'uit' =
                                   nergens (zie taalmodel.py)
  JL_ARCHIEF_REPO, JL_ARCHIEF_TOKEN  waar het archief heen gaat (zie dagarchief.py); zonder: geen archief
"""
import os
import re
import sys
import time
from datetime import datetime, timezone

import eigen
import kansen
import klok
import koppelen
import licht
import netbinnen
import opslag
import dagarchief
import taalmodel
from bronnen import (ALTIJD_HERKANSEN, BRONNEN, REGIOS, concern_naam, drang, groep_voor, kies_bronnen,
                     plekken, uitgezet)
from browser import BrowserSessie, haal_pagina_op, laatste_pagina, vergeet_toestemming
from sites.lijst import GeenLijst, is_wachtpagina

MAX_SECONDEN = int(os.environ.get('JL_MAX_SECONDEN', '600'))
DOEL_SECONDEN = int(os.environ.get('JL_DOEL_SECONDEN', '400'))
RESERVE_MINUTEN = int(os.environ.get('JL_RESERVE_MINUTEN', '135'))


def _aan(naam):
    return os.environ.get(naam, '').strip().lower() in ('1', 'true', 'ja', 'yes')


DEBUG_MAP = os.environ.get('JL_DEBUG_MAP', 'debug')


def _pagina_van(bron):
    """De pagina die het laatst voor deze bron is opgehaald, met de browser of zonder."""
    return next((p for p in (laatste_pagina(), licht.laatste_pagina())
                 if p and p.get('url') == bron['scrape_url']), None)


def _bewaar_pagina(bron, fout):
    """Zet de pagina van een mislukte bron in debug/, zonder scripts en stijlen.
    GitHub Actions bewaart die map een paar dagen bij de run."""
    pagina = _pagina_van(bron)
    if not pagina:
        return
    try:
        html = re.sub(r'(?is)<(script|style|svg|noscript)\b.*?</\1>', '', pagina['html'])
        os.makedirs(DEBUG_MAP, exist_ok=True)
        kop = (f"<!-- bron: {bron['site_id']}\n     gevraagd: {pagina['url']}\n     uitgekomen op: "
               f"{pagina['eind_url']}\n     titel: {pagina['titel']}\n     melding: {fout.splitlines()[0][:300]} -->\n")
        with open(os.path.join(DEBUG_MAP, f"{bron['site_id']}.html"), 'w', encoding='utf-8') as f:
            f.write(kop + html[:600_000])
        print(f"  Pagina bewaard voor onderzoek: uitgekomen op {pagina['eind_url']} ('{pagina['titel'][:80]}')")
    except Exception as e:
        print(f'  Pagina bewaren lukte niet: {e}')


def _scrape(bron):
    """Haalt één bron op. Geeft (artikelen, foutmelding, duur, definitief) terug.
    Definitief betekent: de pagina was in orde maar heeft geen lijst, opnieuw proberen heeft geen zin."""
    start = time.monotonic()
    definitief = False
    try:
        artikelen = bron['scrape']() or []
        fout = None if artikelen else 'Niets gevonden'
        if not artikelen:
            # Stond er een wachtpagina of een controle voor de echte pagina, dan heeft de site zijn
            # lijst wel maar kregen wij hem niet te zien. Dat is een mislukte poging. "Niets
            # gevonden" zou op de site worden uitgelegd als "deze site toont zelf geen lijst".
            titel = ' '.join(((_pagina_van(bron) or {}).get('titel') or '').split())[:80]
            if is_wachtpagina(titel):
                fout = f'NietBinnen: de site zette een wachtpagina voor de lijst (de site toonde: {titel})'
    except GeenLijst as e:
        # De Worker en de site herkennen "Niets gevonden" als "geen lijst", niet als storing.
        # Een wachtpagina of een andere mislukte poging mag daarom nooit zo beginnen.
        artikelen, fout, definitief = [], f'Niets gevonden: {e}', True
    except Exception as e:
        artikelen, fout = [], f'{type(e).__name__}: {e}'
    if fout and not definitief:
        _bewaar_pagina(bron, fout)
    return artikelen, fout, time.monotonic() - start, definitief


def _voorpagina(url):
    """Voor de eigen artikelen: eerst zonder browser, anders met."""
    try:
        return licht.haal(url)
    except licht.LichtFout:
        return haal_pagina_op(url)


def _bewaar(ronde, bron, artikelen, fout, duur):
    """Stuurt het resultaat naar de Worker. Geeft een foutmelding terug als dat mislukt.
    Een bron die op twee borden staat (de WOS) wordt onder elk van zijn plekken opgeslagen."""
    try:
        net_binnen = netbinnen.neem(bron['site_id'])
        for plek in plekken(bron):
            opslag.stuur_bron(ronde, plek, artikelen, succes=not fout, foutmelding=fout, duur=duur,
                              net_binnen=net_binnen)
        return None
    except opslag.OpslagFout as e:
        return str(e)


def _eigen_artikelen(ronde):
    """Verzamelt de artikelen van de eigen sites en stuurt ze naar de Worker.
    Moet binnen de browsersessie draaien. Geeft per site het aantal terug."""
    aantallen = {}
    for site in eigen.EIGEN_SITES:
        try:
            artikelen = eigen.verzamel(site, haal_pagina=_voorpagina)
            antwoord = opslag.stuur_eigen(ronde, site, artikelen)
            aantallen[site['naam']] = len(artikelen)
        except Exception as e:      # mag de ronde nooit breken
            print(f"  ✗ Eigen artikelen van {site['naam']} mislukt: {type(e).__name__}: {e}")
            aantallen[site['naam']] = None
            continue
        _vul_intros_aan(ronde, site, antwoord)
    return aantallen


def _vul_intros_aan(ronde, site, antwoord):
    """Haalt voor eigen artikelen zonder intro de artikelpagina op (hooguit een handvol per site
    per ronde) en stuurt wat daar staat naar de Worker. De Worker zegt welke artikelen dat zijn;
    een oudere Worker zegt niets en dan gebeurt hier niets."""
    zonder = (antwoord or {}).get('zonder_intro') or []
    if not zonder:
        return
    try:
        gelezen = eigen.vul_aan(site, zonder)
        if gelezen:
            opslag.stuur_eigen(ronde, site, gelezen, alleen_tekst=True)
        met = sum(1 for a in gelezen if a.get('intro'))
        print(f"  {site['naam']}: {len(zonder)} zonder intro, {len(gelezen)} artikelpagina's gelezen, "
              f"{met} met intro")
    except Exception as e:          # mag de ronde nooit breken
        print(f"  Intro's van {site['naam']} aanvullen lukte niet: {type(e).__name__}: {e}")


# De recente verhalen van concurrenten per regio, onthouden uit het koppelen: de kansenlijst
# gebruikt ze om te bepalen welke woorden bijzonder zijn.
_recent = {}


def _koppel():
    """Zoekt bij elk recent verhaal van een concurrent het best passende eigen artikel.
    Alleen wat veranderd is gaat terug naar de Worker. Geeft per regio een telling terug."""
    tellingen = {}
    for regio in REGIOS:
        try:
            stof = opslag.haal_koppelstof(regio)
            _recent[regio] = stof.get('concurrent', [])
            uitkomst = koppelen.koppel(stof.get('concurrent', []), stof.get('eigen', []))
            # Wat het taalmodel na een eerdere ronde al beoordeelde blijft gelden. Het model zelf
            # draait pas na de ronde, in een eigen workflow (taalmodel.py).
            uitkomst = taalmodel.voeg_samen(regio, stof.get('concurrent', []), uitkomst)
            gewijzigd = taalmodel.gewijzigd(stof.get('concurrent', []), uitkomst)
            opslag.stuur_koppelingen(regio, gewijzigd)
            telling = {o: sum(1 for k in uitkomst if k['oordeel'] == o)
                       for o in ('gemist', 'twijfel', 'gehad')}
            telling['eigen'] = len(stof.get('eigen', []))
            # Hoe vaak gaf de intro van ons artikel de doorslag, en hoeveel van onze artikelen
            # hebben er een? Alleen aantallen: zo is in het verslag te volgen wat de intro doet.
            telling['met_intro'] = sum(1 for e in stof.get('eigen', []) if e.get('intro'))
            for o in ('gehad', 'twijfel'):
                telling[f'intro_{o}'] = sum(1 for k in uitkomst if k['oordeel'] == o and k.get('via') == 'intro')
            tellingen[regio] = telling
            print(f"  {regio}: {telling['gemist']} niet bij ons, {telling['twijfel']} twijfel, "
                  f"{telling['gehad']} hebben wij ook ({telling['eigen']} eigen artikelen, "
                  f"{len(gewijzigd)} koppelingen bijgewerkt)")
            print(f"    {telling['met_intro']} van de {telling['eigen']} eigen artikelen met intro; via de intro: "
                  f"{telling['intro_gehad']} hebben wij ook, {telling['intro_twijfel']} twijfel")
        except Exception as e:      # mag de ronde nooit breken
            print(f'  ✗ Koppelen voor {regio} mislukt: {type(e).__name__}: {e}')
            tellingen[regio] = None
    return tellingen


def _kansen():
    """Rekent per regio de kansenlijst uit (kansen.py) en stuurt hem naar de Worker."""
    bereik = {p['site_id']: p['bereik'] for b in BRONNEN for p in plekken(b)}
    for regio in REGIOS:
        try:
            uit = kansen.bereken_alles(opslag.haal_kansstof(regio), bereik,
                                       gewichten_uit=_recent.get(regio))
            lijst, onderwerpen = uit['kansen'], uit['onderwerpen']
            opslag.stuur_kansen(regio, lijst, onderwerpen, uit['alle'])
            # Alleen aantallen: het logboek van een ronde is in een openbare repo voor iedereen te
            # lezen, en welk verhaal een redactie mist hoort daar niet in.
            print(f'  {regio}: {onderwerpen} onderwerpen in de lijsten, {len(lijst)} kansen')
        except Exception as e:      # mag de ronde nooit breken
            print(f'  ✗ Kansenlijst voor {regio} mislukt: {type(e).__name__}: {e}')


def _samenvatting_markdown(ronde, resultaten, overgeslagen, totaal_duur, opslagfouten, missen=None,
                           archief=None):
    gelukt = [r for r in resultaten if not r['fout']]
    geen_lijst = [r for r in resultaten if r['fout'] and r.get('definitief')]
    mislukt = [r for r in resultaten if r['fout'] and not r.get('definitief')]
    regels = [
        f'## Journalytics-ronde {ronde}',
        '',
        f'**{len(gelukt)} van {len(resultaten)} bronnen gelukt** in {totaal_duur:.0f} seconden, '
        f'{sum(r["aantal"] for r in gelukt)} artikelen.',
        '',
    ]
    if not opslag.ACTIEF:
        regels += ['Droogloop: er is niets opgeslagen.', '']
    if opslagfouten:
        regels += [f'**Opslaan mislukt bij {len(opslagfouten)} bronnen.** Eerste melding: '
                   f'{opslagfouten[0]}', '']
    if overgeslagen:
        regels += [f'Aan de beurt, maar doorgeschoven naar de volgende ronde omdat de tijd op was: '
                   f'{", ".join(overgeslagen)}', '']
    if missen:
        eigen_tekst = ', '.join(f'{naam} {"mislukt" if n is None else n}'
                                for naam, n in missen['eigen'].items())
        regels += [f'Eigen artikelen gevonden: {eigen_tekst}.', '']
        for regio, t in missen['koppelingen'].items():
            regels.append(f'Wat wij missen, {regio}: koppelen mislukt.' if t is None else
                          f'Wat wij missen, {regio}: {t["gemist"]} niet bij ons, {t["twijfel"]} twijfel, '
                          f'{t["gehad"]} hebben wij ook. Via de intro van ons artikel: '
                          f'{t.get("intro_gehad", 0)} hebben wij ook, {t.get("intro_twijfel", 0)} twijfel '
                          f'({t.get("met_intro", 0)} van de {t["eigen"]} eigen artikelen hebben een intro).')
        regels.append('')
    if archief:
        regels += [f'Archief: {archief}', '']
    if geen_lijst:
        regels += [f'Geen lijst op de pagina (geen storing): {", ".join(r["naam"] for r in geen_lijst)}', '']
    if mislukt:
        regels += ['| Mislukt | Seconden | Melding |', '|---|---|---|']
        for r in mislukt:
            melding = r['fout'].splitlines()[0][:160].replace('|', '/')
            regels.append(f'| {r["naam"]} | {r["duur"]:.1f} | {melding} |')
        regels.append('')
    regels += ['| Bron | Artikelen | Seconden |', '|---|---|---|']
    for r in gelukt:
        regels.append(f'| {r["naam"]} | {r["aantal"]} | {r["duur"]:.1f} |')
    return '\n'.join(regels) + '\n'


def _schrijf_samenvatting(tekst):
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(tekst)


def _minuten_sinds_laatste(rooster, nu):
    """Hoe lang de laatste poging van welke bron dan ook geleden is, in minuten."""
    laatste = None
    for tekst in (rooster or {}).values():
        try:
            t = datetime.strptime(tekst, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        laatste = t if laatste is None or t > laatste else laatste
    return float('inf') if laatste is None else (nu - laatste).total_seconds() / 60


def run():
    start = time.monotonic()
    nu = datetime.now(timezone.utc)
    ronde = nu.strftime('%Y-%m-%dT%H:%M:%SZ')

    alleen = [s.strip() for s in os.environ.get('JL_ALLEEN', '').split(',') if s.strip()]
    alles = _aan('JL_ALLES')
    doel = 0 if (alles or alleen) else DOEL_SECONDEN
    uit, uit_onbekend = uitgezet(os.environ.get('JL_UIT'))
    uit_ids = {b['site_id'] for b in uit}
    if alleen:
        te_doen = [b for b in BRONNEN if b['site_id'] in alleen and b['site_id'] not in uit_ids]
        keuze = 'met de hand gekozen'
    else:
        # Een run uit GitHubs eigen schema is de reserve. In de nachtpauze (klok.py) lopen er geen
        # rondes, dus dan heeft Cloudflare ook niets gemist.
        if os.environ.get('JL_AANLEIDING') == 'schedule' and klok.in_nachtpauze(nu):
            print('Nachtpauze: tussen de ronde van middernacht en 06:00 lopen er geen rondes. '
                  'Deze geplande run slaat over.')
            _schrijf_samenvatting('## Overgeslagen\n\nNachtpauze: tussen de ronde van middernacht en '
                                  '06:00 lopen er geen rondes.\n')
            return 0
        rooster = None if alles else opslag.haal_rooster()
        # De rondes worden gestart door de bewaker in de Worker, 118 tot 128 minuten na de vorige.
        # GitHubs eigen schema blijft als reserve staan en doet alleen iets als Cloudflare een
        # ronde gemist heeft. Tot 11 december 2026 sprong de reserve al na een uur in; dat gaf een
        # extra ronde terwijl Cloudflare gewoon werkte.
        geleden = _minuten_sinds_laatste(rooster, nu)
        if os.environ.get('JL_AANLEIDING') == 'schedule' and geleden < RESERVE_MINUTEN:
            print(f'De laatste ronde is {geleden:.0f} minuten geleden; Cloudflare is nog niet te laat. '
                  'Deze geplande run slaat over.')
            _schrijf_samenvatting(f'## Overgeslagen\n\nDe laatste ronde is {geleden:.0f} minuten geleden. '
                                  f'De reserve van GitHub springt pas in na {RESERVE_MINUTEN} minuten, '
                                  'als Cloudflare een ronde gemist heeft.\n')
            return 0
        te_doen = kies_bronnen(nu, alles=alles, laatste=rooster, uit=uit)
        keuze = ('alle bronnen' if alles else 'wat het langst wacht' if rooster is not None
                 else f'vaste indeling op de klok, blok {groep_voor(nu) + 1} van de dag')

    # Welke bronnen echt aan de beurt zijn (hun acht of vierentwintig uur zijn om). De rest van de
    # rij gaat alleen mee als er tijd over is; komt zo'n bron niet aan bod, dan is er niets aan de
    # hand en telt hij niet als overgeslagen.
    if alleen or alles or rooster is None:
        aan_de_beurt = {b['site_id'] for b in te_doen}
    else:
        aan_de_beurt = {b['site_id'] for b in te_doen
                        if b['ritme'] == '2u' or drang(b, nu, rooster) >= 1}

    print('=' * 60)
    print(f'Journalytics, ronde {ronde} ({keuze})')
    per_ritme = ', '.join(f"{sum(1 for b in te_doen if b['ritme'] == r)} op {r}" for r in ('2u', '8u', '24u'))
    extra = len(te_doen) - len(aan_de_beurt)
    print(f'{len(te_doen)} van {len(BRONNEN) - len(uit)} bronnen in de rij ({per_ritme})'
          + (f', waarvan {extra} alleen als er tijd over is' if extra else '')
          + ('' if opslag.ACTIEF else ', DROOGLOOP: er wordt niets opgeslagen'))
    if uit:
        per_concern = {}
        for b in uit:
            per_concern[b['concern']] = per_concern.get(b['concern'], 0) + 1
        print('Uitgezet met JL_UIT: ' + ', '.join(f'{concern_naam(c)} ({n})' for c, n in per_concern.items()))
    if uit_onbekend:
        print(f"JL_UIT bevat iets dat geen uitgever of bron is: {', '.join(uit_onbekend)}")
    print('=' * 60)

    # De Worker hoort elke ronde welke bronnen uit staan, ook als dat er geen zijn: zo verdwijnen
    # ze van het bord en komen ze terug zodra JL_UIT weer leeg is.
    uit_fout = None
    try:
        opslag.meld_uit([dict(p, concern=b['concern'], concern_naam=concern_naam(b['concern']))
                         for b in uit for p in plekken(b)], uit_onbekend)
    except opslag.OpslagFout as e:
        # Een Worker van vóór 22 december 2026 kent dit pad nog niet (404). Staat er niets uit,
        # dan is er ook niets misgegaan.
        if uit or '404' not in str(e):
            uit_fout = str(e)
            print(f'✗ Doorgeven welke bronnen uit staan mislukt: {e}')

    resultaten, overgeslagen, opslagfouten = [], [], []
    if uit_fout:
        opslagfouten.append(uit_fout)
    kon_wachten = 0
    licht.begin_ronde()

    with BrowserSessie():
        for bron in te_doen:
            verstreken = time.monotonic() - start
            # Na het doel gaan alleen de snelle bronnen nog mee. De rest wacht op de volgende
            # ronde en staat dan verder vooraan. Was zo'n bron echt aan de beurt, dan telt hij
            # als overgeslagen; anders kon hij nog wachten.
            if verstreken > MAX_SECONDEN or (doel and verstreken > doel and bron['ritme'] != '2u'):
                if bron['site_id'] in aan_de_beurt:
                    overgeslagen.append(bron['naam'])
                else:
                    kon_wachten += 1
                continue
            print(f"\n→ {bron['naam']}")
            artikelen, fout, duur, definitief = _scrape(bron)
            resultaten.append({'bron': bron, 'naam': bron['naam'], 'artikelen': artikelen,
                               'aantal': len(artikelen), 'fout': fout, 'duur': duur,
                               'definitief': definitief})
            print(f"  – Geen lijst op de pagina ({duur:.1f}s)" if definitief
                  else f"  ✗ {fout.splitlines()[0]} ({duur:.1f}s)" if fout
                  else f"  ✓ {len(artikelen)} artikelen ({duur:.1f}s)")
            if not fout:
                opslagfout = _bewaar(ronde, bron, artikelen, None, duur)
                if opslagfout:
                    opslagfouten.append(opslagfout)
                    print(f'  ✗ {opslagfout}')

        # Tweede kans voor bronnen die mislukten, zolang er tijd over is
        for r in [r for r in resultaten if r['fout']]:
            bron = r['bron']
            binnen_de_tijd = time.monotonic() - start <= (doel + 10 if doel else MAX_SECONDEN)
            if not r['definitief'] and (binnen_de_tijd or bron['ritme'] == '2u'
                                        or bron['site_id'] in ALTIJD_HERKANSEN):
                print(f"\n↻ {bron['naam']} (tweede poging)")
                vergeet_toestemming(bron['scrape_url'])
                artikelen, fout, duur, definitief = _scrape(bron)
                r.update(artikelen=artikelen, aantal=len(artikelen), fout=fout,
                         duur=r['duur'] + duur, definitief=definitief)
                print(f"  ✗ {fout.splitlines()[0]}" if fout
                      else f"  ✓ {len(artikelen)} artikelen")
            opslagfout = _bewaar(ronde, bron, r['artikelen'], r['fout'], r['duur'])
            if opslagfout:
                opslagfouten.append(opslagfout)
                print(f'  ✗ {opslagfout}')

        missen = None
        if not _aan('JL_ZONDER_MISSEN') and not alleen:
            print('\n→ Eigen artikelen voor "wat wij missen"')
            missen = {'eigen': _eigen_artikelen(ronde)}

    if missen is not None:
        print('\n→ Koppelen: wat hebben wij ook, wat niet')
        missen['koppelingen'] = _koppel()
        print('\n→ Kansenlijst: wat staat er nu het zwaarst in de lijsten')
        _kansen()
    eigen.vergeet_paginas()

    archief = None
    if not alleen:
        print('\n→ Archief: afgeronde dagen wegschrijven')
        archief = dagarchief.werk_bij(nu)
        print(f'  {archief}')

    totaal_duur = time.monotonic() - start
    gelukt = [r for r in resultaten if not r['fout']]
    geen_lijst = [r for r in resultaten if r['fout'] and r['definitief']]
    mislukt = [r for r in resultaten if r['fout'] and not r['definitief']]

    rijen = {}
    try:
        rijen = opslag.rond_af(ronde, {
            'bronnen_gelukt': len(gelukt),
            'bronnen_mislukt': len(mislukt) + len(geen_lijst),
            'bronnen_overgeslagen': len(overgeslagen),
            'artikelen': sum(r['aantal'] for r in gelukt),
            'duur_seconden': round(totaal_duur, 1),
        })
    except opslag.OpslagFout as e:
        opslagfouten.append(str(e))
        print(f'✗ Afronden mislukt: {e}')

    verslag = _samenvatting_markdown(ronde, resultaten, overgeslagen, totaal_duur, opslagfouten, missen,
                                     archief)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(verslag)

    print(f"\nKlaar: {len(gelukt)} gelukt, {len(geen_lijst)} zonder lijst, {len(mislukt)} mislukt, "
          f"{len(overgeslagen)} overgeslagen, {totaal_duur:.0f}s"
          + (f" ({kon_wachten} bronnen die nog konden wachten zijn niet aan bod gekomen)" if kon_wachten else ''))
    if rijen.get('rijen_gelezen') is not None:
        # Cloudflare geeft gratis 5 miljoen gelezen en 100.000 geschreven rijen per dag; het
        # statusscherm telt ze op
        print(f"In de database deze ronde: {rijen['rijen_gelezen']} rijen gelezen, "
              f"{rijen.get('rijen_geschreven')} geschreven")

    # De run telt als mislukt (GitHub mailt je dan) als opslaan niet lukte
    # of als meer dan de helft van de bronnen niets opleverde.
    if opslagfouten:
        return 1
    if resultaten and len(mislukt) > len(resultaten) / 2:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(run())
