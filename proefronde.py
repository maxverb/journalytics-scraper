"""Proefronde: leest een stel bronnen één keer en slaat niets op.

Bedoeld voor nieuwe bronnen, vóór ze op het bord komen. Per bron zie je of de lijst gevonden
wordt, hoeveel verhalen erin staan en hoe lang het duurde. Onderaan staat wat de bronnen een
gewone ronde kosten. Koppen van artikelen komen niet in het verslag, alleen aantallen.

Welke bronnen (omgevingsvariabelen, de eerste die gezet is telt):
  JL_PROEF_BRONNEN=ad_delft,wos_nl   deze bronnen
  JL_PROEF_REGIO=brabant,zeeland     alle bronnen van deze regio's, met de eigen artikelen erbij
  JL_PROEF_BASIS=.basis              alles wat nieuw of veranderd is tegenover de code in die map
                                     (de workflow zet daar de stand van main neer). Is er aan de
                                     scrapers zelf gesleuteld, dan gaat er een steekproef van de
                                     bestaande bronnen mee.
  JL_PROEF_MAX=250                   hooguit zoveel bronnen
  JL_PROEF_UIT=proefronde.json       waar de uitkomst als JSON komt

De proefronde eindigt met een fout als een nieuwe of zelf gekozen bron een storing geeft, of als
de eigen artikelen van een nieuwe omroep niet op te halen zijn. "Geen lijst op de pagina" is geen
storing: zo'n pagina bestaat maar heeft op dit moment geen lijst.

Bij de eigen artikelen staat per omroep ook wat er voor de vergelijking te halen is: waar de feed
staat, hoeveel artikelen er een intro en trefwoorden in hebben, en of de intro anders van de
artikelpagina te lezen is (een proef met een paar artikelen). Is er aan eigen.py gewerkt, dan gaan
alle omroepen mee en de bronnen die elke ronde meegaan, en staat in het verslag wat de intro in de
vergelijking doet: hoeveel verhalen van die bronnen "hebben wij ook" zijn op de koppen alleen en
hoeveel met de intro erbij. Altijd alleen aantallen.
"""
import hashlib
import json
import os
import subprocess
import sys
import time

import eigen
import koppelen
import licht
from bronnen import BRONNEN, concern_naam, plekken
from browser import BrowserSessie, vergeet_toestemming
from main import _scrape, _voorpagina, bij_wachtpagina

HIER = os.path.dirname(os.path.abspath(__file__))
MAX_BRONNEN = int(os.environ.get('JL_PROEF_MAX', '250'))
PAGINA_PROEF = 5        # zoveel artikelpagina's per omroep om te zien of de intro daar te lezen is
UIT = os.environ.get('JL_PROEF_UIT', 'proefronde.json')

# Bestanden waar elke scraper op leunt. Verandert er hier iets, dan kan een bestaande bron breken
# zonder dat zijn regel in bronnen.py veranderd is.
GEREEDSCHAP = ('browser.py', 'licht.py', 'eigen.py', 'netbinnen.py', 'proefronde.py', 'requirements.txt')

# Welk deel van de rondes een bron meegaat en hoe vaak per dag, per ritme (zie bronnen.py)
AANDEEL = {'2u': 1, '8u': 1 / 3, '24u': 1 / 5}
PER_DAG = {'2u': 10, '8u': 5, '24u': 2}
# Wat een meting aan geschreven rijen kost bij Cloudflare (gratis: 100.000 per dag), gemeten op
# de lokale Worker op 23 december 2026: drie rijen vast, vier per verhaal dat er al stond en
# vijf per nieuw verhaal. Een omroep met een eigen site schrijft daarnaast zijn nieuwe en veranderde
# eigen artikelen (de rest één keer per dag) en de koppelingen voor "wat wij missen".
RIJEN_VAST = 3
RIJEN_PER_VERHAAL = 4.5
RIJEN_PER_OMROEP = 1200

_STAND_VAN_BASIS = '''
import json, bronnen
try:
    import eigen
    eigen_ids = [s["site_id"] for s in eigen.EIGEN_SITES]
except Exception:
    eigen_ids = []
print(json.dumps({"bronnen": {b["site_id"]: [b.get("scrape_url"), b.get("soort")] for b in bronnen.BRONNEN},
                  "eigen": eigen_ids}))
'''


def _lijst(naam):
    return [s.strip() for s in os.environ.get(naam, '').replace(';', ',').replace(' ', ',').split(',') if s.strip()]


def _vingerafdruk(map_, bestand):
    try:
        with open(os.path.join(map_, bestand), 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _gereedschap_veranderd(basis):
    """Welke bestanden waar de scrapers op leunen anders zijn dan in de basis."""
    bestanden = list(GEREEDSCHAP)
    for map_ in (HIER, basis):
        try:
            bestanden += [os.path.join('sites', f) for f in os.listdir(os.path.join(map_, 'sites')) if f.endswith('.py')]
        except OSError:
            pass
    return sorted({b for b in bestanden if _vingerafdruk(HIER, b) != _vingerafdruk(basis, b)})


def _steekproef():
    """Een paar bestaande bronnen van elke soort: alle eigen sites en van elke uitgever met meer
    dan één bron de eerste per soort."""
    aantal = {}
    for b in BRONNEN:
        aantal[b['concern']] = aantal.get(b['concern'], 0) + 1
    gezien, keuze = set(), []
    for b in BRONNEN:
        sleutel = (b['soort'], b['concern'])
        if b['soort'] == 'eigen' or (aantal[b['concern']] > 1 and sleutel not in gezien):
            gezien.add(sleutel)
            keuze.append(b)
    return keuze


def kies():
    """Geeft (bronnen, eigen sites, uitleg, steekproef) terug. Wat in de steekproef zit mag
    mislukken zonder dat de proefronde als mislukt telt."""
    per_id = {b['site_id']: b for b in BRONNEN}
    los = _lijst('JL_PROEF_BRONNEN')
    regios = set(_lijst('JL_PROEF_REGIO'))
    basis = os.environ.get('JL_PROEF_BASIS', '').strip()

    if los:
        onbekend = [s for s in los if s not in per_id]
        if onbekend:
            print(f"Onbekende bronnen in JL_PROEF_BRONNEN: {', '.join(onbekend)}")
        gekozen = [per_id[s] for s in los if s in per_id]
        eigen_sites = [s for s in eigen.EIGEN_SITES if s['site_id'] in los]
        return gekozen, eigen_sites, f'{len(gekozen)} met de hand gekozen bronnen', set()

    if regios:
        bekend = {p['regio'] for b in BRONNEN for p in plekken(b)}
        for r in sorted(regios - bekend):
            print(f"De regio '{r}' heeft geen bronnen in bronnen.py.")
        gekozen = [b for b in BRONNEN if regios & {p['regio'] for p in plekken(b)}]
        eigen_sites = [s for s in eigen.EIGEN_SITES if s['regio'] in regios]
        return gekozen, eigen_sites, f"alle bronnen van {', '.join(sorted(regios))}", set()

    if basis:
        try:
            uit = subprocess.run([sys.executable, '-c', _STAND_VAN_BASIS], cwd=basis, capture_output=True,
                                 text=True, timeout=180, check=True).stdout
            oud = json.loads(uit.strip().splitlines()[-1])
        except Exception as e:
            print(f'De stand van de basis was niet te lezen ({type(e).__name__}); alleen een steekproef.')
            proef = _steekproef()
            return proef, [], 'een steekproef van de bestaande bronnen', {b['site_id'] for b in proef}
        nieuw = [b for b in BRONNEN if b['site_id'] not in oud['bronnen']]
        anders = [b for b in BRONNEN if b['site_id'] in oud['bronnen']
                  and oud['bronnen'][b['site_id']] != [b['scrape_url'], b['soort']]]
        eigen_sites = [s for s in eigen.EIGEN_SITES if s['site_id'] not in oud['eigen']]
        gekozen = nieuw + anders
        uitleg = f'{len(nieuw)} nieuwe en {len(anders)} veranderde bronnen'
        steekproef = set()
        veranderd = _gereedschap_veranderd(basis)
        if veranderd:
            al = {b['site_id'] for b in gekozen}
            erbij = [b for b in _steekproef() if b['site_id'] not in al]
            # Is er aan het ophalen van de eigen artikelen gewerkt, dan gaan alle omroepen mee en
            # de bronnen die elke ronde meegaan (de grote steden): daarmee is te zien wat de
            # intro in de vergelijking doet. Een bestaande omroep mag haperen zonder rood kruis.
            if 'eigen.py' in veranderd:
                al |= {b['site_id'] for b in erbij}
                erbij += [b for b in BRONNEN if b['ritme'] == '2u' and b['site_id'] not in al]
                steekproef |= {s['site_id'] for s in eigen.EIGEN_SITES if s['site_id'] in oud['eigen']}
                eigen_sites = list(eigen.EIGEN_SITES)
            steekproef |= {b['site_id'] for b in erbij}
            gekozen += erbij
            uitleg += (f", plus een steekproef van {len(erbij)} bestaande bronnen omdat er aan de scrapers "
                       f"is gewerkt ({', '.join(veranderd[:6])}{' en meer' if len(veranderd) > 6 else ''})")
        return gekozen, eigen_sites, uitleg, steekproef

    return None, None, None, None


# De verhalen van de bronnen van deze proefronde, per site_id. Alleen in het geheugen, voor de
# vergelijking met de eigen artikelen; er komt niets van in het verslag behalve aantallen.
_verhalen = {}


def _proef_bron(bron):
    artikelen, fout, duur, definitief = _scrape(bron)
    if fout and not definitief and not bij_wachtpagina(fout):
        print('  ↻ tweede poging')
        vergeet_toestemming(bron['scrape_url'])
        artikelen, fout, duur2, definitief = _scrape(bron)
        duur += duur2
    _verhalen[bron['site_id']] = artikelen or []
    onvolledig = sum(1 for a in artikelen if not (a.get('titel') and a.get('url')))
    status = 'gelukt' if not fout else 'geen lijst' if definitief else 'mislukt'
    melding = None if not fout else ' '.join(fout.split())[:200]
    if status == 'gelukt' and onvolledig:
        melding = f'{onvolledig} van de {len(artikelen)} verhalen zonder kop of adres'
    return {
        'site_id': bron['site_id'], 'naam': bron['naam'], 'soort': bron['soort'], 'ritme': bron['ritme'],
        'concern': bron['concern'], 'regio': sorted({p['regio'] for p in plekken(bron)}),
        'status': status, 'aantal': len(artikelen), 'onvolledig': onvolledig,
        'duur': round(duur, 1), 'melding': melding,
    }


def _proef_eigen(site):
    """Haalt de eigen artikelen van één omroep op en kijkt wat er voor de vergelijking te halen is.
    Geeft (uitkomst voor het verslag, de artikelen). In de uitkomst staan alleen aantallen."""
    artikelen = eigen.verzamel(site, haal_pagina=_voorpagina)
    feed = eigen.feed_adres.get(site['site_id'])
    met_intro = sum(1 for a in artikelen if a.get('intro'))
    met_trefwoorden = sum(1 for a in artikelen if a.get('trefwoorden'))
    # De proef met de artikelpagina: de nieuwste artikelen zonder intro
    zonder = sorted((a for a in artikelen if not a.get('intro')), key=lambda a: a.get('publicatie_tijd') or '', reverse=True)
    gelezen = eigen.vul_aan(site, zonder, maximum=PAGINA_PROEF) if zonder else []
    per_id = {a['publisher_id']: a for a in gelezen}
    for a in artikelen:
        g = per_id.get(a['publisher_id'])
        if g and (g.get('intro') or g.get('trefwoorden')):
            a['intro'] = a.get('intro') or g.get('intro') or ''
            a['trefwoorden'] = a.get('trefwoorden') or g.get('trefwoorden') or []
    pagina_intro = sum(1 for a in gelezen if a.get('intro'))
    pad = None
    if feed:
        pad = feed[len(site['basis']):] if feed.startswith(site['basis']) else feed
    uit = {'site_id': site['site_id'], 'naam': site['naam'], 'regio': site['regio'], 'aantal': len(artikelen), 'melding': None,
           'feed': pad, 'met_intro': met_intro, 'met_trefwoorden': met_trefwoorden,
           'zonder_intro': len(zonder), 'pagina_geprobeerd': min(len(zonder), PAGINA_PROEF),
           'pagina_gelezen': len(gelezen), 'pagina_met_intro': pagina_intro}
    print(f"    feed: {pad or 'geen'}; {met_intro} met intro en {met_trefwoorden} met trefwoorden uit de feed; "
          f"artikelpagina: {len(gelezen)} van {uit['pagina_geprobeerd']} gelezen, {pagina_intro} met intro")
    return uit, artikelen


def _vergelijk(eigen_per_regio, uitkomsten):
    """Wat doet de intro in de vergelijking? Per regio de verhalen van de bronnen uit deze
    proefronde tegen de eigen artikelen, één keer op de koppen alleen en één keer met de intro
    erbij. Geeft per regio alleen aantallen."""
    nu = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    per_regio = {}
    for u in uitkomsten:
        if u['soort'] in ('eigen', 'trending'):
            continue
        for regio in u['regio']:
            per_regio.setdefault(regio, []).extend(_verhalen.get(u['site_id'], []))
    uit = []
    for regio, eigen_artikelen in eigen_per_regio.items():
        concurrent, gezien = [], set()
        for a in per_regio.get(regio, []):
            if a.get('titel') and a.get('url') and a['url'] not in gezien:
                gezien.add(a['url'])
                concurrent.append({'id': len(concurrent) + 1, 'titel': a['titel'], 'url': a['url'],
                                   'sectie': a.get('sectie'), 'eerste_gezien': nu})
        if not concurrent or not eigen_artikelen:
            continue
        ons = [dict(a, id=i + 1, eerste_gezien=nu) for i, a in enumerate(eigen_artikelen)]
        kaal = [{k: v for k, v in a.items() if k not in ('intro', 'trefwoorden')} for a in ons]
        op_koppen = koppelen.koppel(concurrent, kaal)
        met_intro = koppelen.koppel(concurrent, ons)
        tel = lambda rij, oordeel: sum(1 for k in rij if k['oordeel'] == oordeel)
        uit.append({'regio': regio, 'verhalen': len(concurrent), 'eigen': len(ons),
                    'eigen_met_intro': sum(1 for a in ons if a.get('intro')),
                    'koppen': {'gehad': tel(op_koppen, 'gehad'), 'twijfel': tel(op_koppen, 'twijfel')},
                    'intro': {'gehad': tel(met_intro, 'gehad'), 'twijfel': tel(met_intro, 'twijfel')}})
    return uit


def _kosten(uitkomsten, regios_met_eigen_site):
    """Wat deze bronnen een gewone ronde kosten, uit de gemeten duur. Een bron die mislukte telt
    mee met de tijd die hij kostte."""
    seconden = sum(u['duur'] * AANDEEL[u['ritme']] for u in uitkomsten) + 8 * regios_met_eigen_site
    rijen = sum(PER_DAG[u['ritme']] * (RIJEN_VAST + (RIJEN_PER_VERHAAL * u['aantal'] if u['status'] == 'gelukt' else 0))
                for u in uitkomsten)
    return {'seconden_per_ronde': round(seconden),
            'rijen_per_dag': round(rijen + RIJEN_PER_OMROEP * regios_met_eigen_site)}


def _verslag(uitleg, uitkomsten, eigen_uitkomsten, kosten, steekproef, afgekapt, vergelijking=()):
    n = {s: sum(1 for u in uitkomsten if u['status'] == s) for s in ('gelukt', 'geen lijst', 'mislukt')}
    regels = ['## Proefronde', '', f'Geprobeerd: {uitleg}. Er is niets opgeslagen.', '']
    if afgekapt:
        regels += [f'Let op: {afgekapt} bronnen zijn niet geprobeerd, omdat een proefronde hooguit '
                   f'{MAX_BRONNEN} bronnen leest.', '']
    regels += [f"**{n['gelukt']} gelukt, {n['geen lijst']} zonder lijst, {n['mislukt']} mislukt.**", '']
    regels += [f"Deze bronnen kosten in een gewone ronde ongeveer **{kosten['seconden_per_ronde']} seconden** "
               f"en schrijven ongeveer **{kosten['rijen_per_dag']} rijen per dag** (gratis zijn er 100.000 per dag "
               'voor alle omroepen samen; het echte getal staat op het statusscherm). Gerekend met de duur '
               'en de lijsten van deze ene meting, dus een schatting.', '']
    if eigen_uitkomsten:
        regels += ['### Eigen artikelen', '',
                   '| Omroep | Artikelen | Feed | Met intro uit de feed | Met trefwoorden | Intro van de artikelpagina (proef) |',
                   '|---|---|---|---|---|---|']
        for e in eigen_uitkomsten:
            if e['aantal'] is None:
                regels.append(f"| {e['naam']} | mislukt: {e['melding'] or ''} | | | | |")
                continue
            proef = ('niet nodig' if not e.get('zonder_intro') else
                     f"{e.get('pagina_met_intro', 0)} van {e.get('pagina_geprobeerd', 0)} geprobeerd")
            regels.append(f"| {e['naam']} | {e['aantal']} | {e.get('feed') or 'geen'} | {e.get('met_intro', 0)} | "
                          f"{e.get('met_trefwoorden', 0)} | {proef} |")
        regels += ['']
        kaal = [e['naam'] for e in eigen_uitkomsten if e['aantal'] and not e.get('met_intro') and not e.get('pagina_met_intro')]
        if kaal:
            regels += [f"Let op: van {', '.join(kaal)} is geen intro te vinden, niet in de feed en niet op de "
                       'artikelpagina. De vergelijking gaat daar alleen op de koppen.', '']
    if vergelijking:
        regels += ['### Wat de intro in de vergelijking doet', '',
                   'De verhalen van de bronnen uit deze proefronde tegen de eigen artikelen van nu. Alleen aantallen.', '',
                   '| Regio | Verhalen van concurrenten | Eigen artikelen (met intro) | Hebben wij ook, op de koppen | Hebben wij ook, met de intro | Twijfel, op de koppen | Twijfel, met de intro |',
                   '|---|---|---|---|---|---|---|']
        regels += [f"| {v['regio']} | {v['verhalen']} | {v['eigen']} ({v['eigen_met_intro']}) | {v['koppen']['gehad']} | "
                   f"{v['intro']['gehad']} | {v['koppen']['twijfel']} | {v['intro']['twijfel']} |" for v in vergelijking]
        regels += ['']
    slecht = [u for u in uitkomsten if u['status'] != 'gelukt' or u['melding']]
    if slecht:
        regels += ['### Niet in orde', '', '| Bron | Soort | Uitkomst | Melding |', '|---|---|---|---|']
        regels += [f"| {u['naam']}{' (steekproef)' if u['site_id'] in steekproef else ''} | {u['soort']} | "
                   f"{u['status']} | {(u['melding'] or '').replace('|', '/')} |" for u in slecht]
        regels += ['']
    regels += ['### Alle bronnen', '', '| Bron | Soort | Ritme | Uitgever | Verhalen | Seconden |',
               '|---|---|---|---|---|---|']
    regels += [f"| {u['naam']} | {u['soort']} | {u['ritme']} | {concern_naam(u['concern'])} | "
               f"{u['aantal'] if u['status'] == 'gelukt' else u['status']} | {u['duur']} |" for u in uitkomsten]
    return '\n'.join(regels) + '\n'


def _meet_nieuwsnl():
    """Tijdelijke meting: hoe oud zijn de verhalen in "Meest gelezen", en wanneer ontbreekt het blok."""
    import re
    from datetime import datetime, timezone
    from sites import platforms
    def leeftijd(soup):
        m = re.search(r'"?(?:datePublished|article:published_time)"?[^0-9]{1,30}(20\d\d-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?)', str(soup))
        if not m:
            return '?'
        t = datetime.fromisoformat(m.group(1).replace('Z', '+00:00'))
        t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        return f'{(datetime.now(timezone.utc) - t).total_seconds() / 3600:.0f}u'
    for p in ('etten-leur', 'dongen', 'arnhem', 'venlo', 'gilze-en-rijen', 'oosterhout', 'waalwijk'):
        try:
            voor = licht.haal(f'https://{p}.nieuws.nl/')
            for i, a in enumerate(platforms.nieuws_nl_artikelen(voor, 6)):
                time.sleep(1)
                s = licht.haal(a)
                lijst = platforms.nieuws_nl(s)
                koppen = [' '.join(h.get_text(' ', strip=True).split())[:30] for h in s.select('section h2, section h3')][:6]
                print(f'METING {p} artikel {i + 1} oud {leeftijd(s)} blok {None if lijst is None else len(lijst)} secties {koppen if i == 0 else ""}')
                if lijst and i == 0:
                    for href, _ in lijst[:5]:
                        time.sleep(1)
                        print(f'METING {p}   in de lijst: oud {leeftijd(licht.haal(platforms.urljoin(a, href) if hasattr(platforms, "urljoin") else href))}')
        except Exception as e:
            print(f'METING {p} fout {type(e).__name__}: {e}')


def run():
    _meet_nieuwsnl()
    start = time.monotonic()
    gekozen, eigen_sites, uitleg, steekproef = kies()
    if gekozen is None:
        print('Zeg welke bronnen: JL_PROEF_BRONNEN, JL_PROEF_REGIO of JL_PROEF_BASIS. Zie de uitleg bovenin '
              'proefronde.py.')
        return 2
    afgekapt = max(0, len(gekozen) - MAX_BRONNEN)
    gekozen = gekozen[:MAX_BRONNEN]

    print('=' * 60)
    print(f'Journalytics, proefronde: {uitleg}')
    print('Er wordt niets opgeslagen.')
    print('=' * 60)
    if not gekozen and not eigen_sites:
        print('Niets te proberen: er zijn geen nieuwe of veranderde bronnen.')
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
                f.write('## Proefronde\n\nNiets te proberen: er zijn geen nieuwe of veranderde bronnen.\n')
        return 0

    uitkomsten, eigen_uitkomsten = [], []
    licht.begin_ronde()
    with BrowserSessie():
        for bron in gekozen:
            print(f"\n→ {bron['naam']} ({bron['soort']}, {bron['ritme']})")
            u = _proef_bron(bron)
            uitkomsten.append(u)
            print(f"  ✓ {u['aantal']} verhalen ({u['duur']}s)" + (f", {u['melding']}" if u['melding'] else '')
                  if u['status'] == 'gelukt' else
                  f"  – geen lijst op de pagina ({u['duur']}s)" if u['status'] == 'geen lijst' else
                  f"  ✗ {u['melding']} ({u['duur']}s)")
        if eigen_sites:
            print('\n→ Eigen artikelen')
        eigen_per_regio = {}
        for site in eigen_sites:
            try:
                uitkomst, artikelen = _proef_eigen(site)
                eigen_uitkomsten.append(uitkomst)
                eigen_per_regio.setdefault(site['regio'], []).extend(artikelen)
            except Exception as e:
                print(f"  ✗ Eigen artikelen van {site['naam']} mislukt: {type(e).__name__}: {e}")
                eigen_uitkomsten.append({'site_id': site['site_id'], 'naam': site['naam'], 'aantal': None,
                                         'melding': f'{type(e).__name__}: {e}'[:200]})
    eigen.vergeet_paginas()

    vergelijking = []
    try:
        vergelijking = _vergelijk(eigen_per_regio, uitkomsten)
        for v in vergelijking:
            print(f"  vergelijking {v['regio']}: {v['verhalen']} verhalen; hebben wij ook {v['koppen']['gehad']} op de koppen, "
                  f"{v['intro']['gehad']} met de intro; twijfel {v['koppen']['twijfel']} en {v['intro']['twijfel']}")
    except Exception as e:          # de vergelijking is een extra; de proefronde gaat erom of de bronnen werken
        print(f'  De vergelijking lukte niet: {type(e).__name__}: {e}')
    _verhalen.clear()

    kosten = _kosten(uitkomsten, len({s['regio'] for s in eigen_sites}))
    n = {s: sum(1 for u in uitkomsten if u['status'] == s) for s in ('gelukt', 'geen lijst', 'mislukt')}
    verslag = _verslag(uitleg, uitkomsten, eigen_uitkomsten, kosten, steekproef, afgekapt, vergelijking)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(verslag)
    with open(UIT, 'w', encoding='utf-8') as f:
        json.dump({'uitleg': uitleg, 'bronnen': uitkomsten, 'eigen': eigen_uitkomsten, 'kosten': kosten,
                   'vergelijking': vergelijking,
                   'steekproef': sorted(steekproef), 'niet_geprobeerd': afgekapt}, f, ensure_ascii=False, indent=1)

    print(f"\nKlaar: {n['gelukt']} gelukt, {n['geen lijst']} zonder lijst, {n['mislukt']} mislukt, "
          f"{time.monotonic() - start:.0f}s")
    print(f"In een gewone ronde: ongeveer {kosten['seconden_per_ronde']} seconden en "
          f"{kosten['rijen_per_dag']} rijen per dag.")
    for u in uitkomsten:
        if u['status'] != 'gelukt':
            print(f"  {u['status']}: {u['naam']}{' (steekproef)' if u['site_id'] in steekproef else ''}"
                  + (f": {u['melding']}" if u['status'] == 'mislukt' else ''))

    # Een storing bij een nieuwe of zelf gekozen bron, of eigen artikelen die niet komen: rood.
    # Een bestaande bron uit de steekproef mag haperen; dat staat wel in het verslag.
    storing = [u for u in uitkomsten if u['status'] == 'mislukt' and u['site_id'] not in steekproef]
    zonder_eigen = [e for e in eigen_uitkomsten if not e['aantal'] and e['site_id'] not in steekproef]
    if storing or zonder_eigen:
        print(f'\n✗ Niet in orde: {len(storing)} bronnen met een storing'
              + (f", eigen artikelen ontbreken van {', '.join(e['naam'] for e in zonder_eigen)}" if zonder_eigen else ''))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(run())
