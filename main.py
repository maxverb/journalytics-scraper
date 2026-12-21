"""Journalytics-scraper: de meest-gelezen-lijsten van de concurrenten van Omroep West en Rijnmond.

Draait elke 2 uur op GitHub Actions. Elke ronde haalt de vier grote AD-regio's en de eigen
sites op, plus één derde van de overige bronnen. Zo komt elke kleine bron elke 6 uur langs.

Instellingen (omgevingsvariabelen):
  JL_WORKER_URL, JL_INGEST_TOKEN   waar de resultaten heen gaan; zonder deze twee: droogloop
  JL_ALLES=1                       alle bronnen in één ronde (voor een testrun)
  JL_ALLEEN=ad_delft,wos_nl        alleen deze bronnen
  JL_MAX_SECONDEN=600              stop met nieuwe bronnen na zoveel seconden
"""
import os
import re
import sys
import time
from datetime import datetime, timezone

import opslag
from bronnen import BRONNEN, groep_voor, kies_bronnen
from browser import BrowserSessie, laatste_pagina, vergeet_toestemming

MAX_SECONDEN = int(os.environ.get('JL_MAX_SECONDEN', '600'))


def _aan(naam):
    return os.environ.get(naam, '').strip().lower() in ('1', 'true', 'ja', 'yes')


DEBUG_MAP = os.environ.get('JL_DEBUG_MAP', 'debug')


def _bewaar_pagina(bron, fout):
    """Zet de pagina van een mislukte bron in debug/, zonder scripts en stijlen.
    GitHub Actions bewaart die map een paar dagen bij de run."""
    pagina = laatste_pagina()
    if not pagina or pagina.get('url') != bron['scrape_url']:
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
    """Haalt één bron op. Geeft (artikelen, foutmelding, duur) terug."""
    start = time.monotonic()
    try:
        artikelen = bron['scrape']() or []
        fout = None if artikelen else 'Niets gevonden'
    except Exception as e:
        artikelen, fout = [], f'{type(e).__name__}: {e}'
    if fout:
        _bewaar_pagina(bron, fout)
    return artikelen, fout, time.monotonic() - start


def _bewaar(ronde, bron, artikelen, fout, duur):
    """Stuurt het resultaat naar de Worker. Geeft een foutmelding terug als dat mislukt."""
    try:
        opslag.stuur_bron(ronde, bron, artikelen, succes=not fout, foutmelding=fout, duur=duur)
        return None
    except opslag.OpslagFout as e:
        return str(e)


def _samenvatting_markdown(ronde, resultaten, overgeslagen, totaal_duur, opslagfouten):
    gelukt = [r for r in resultaten if not r['fout']]
    mislukt = [r for r in resultaten if r['fout']]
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
        regels += [f'Overgeslagen omdat de tijd op was: {", ".join(overgeslagen)}', '']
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


def run():
    start = time.monotonic()
    nu = datetime.now(timezone.utc)
    ronde = nu.strftime('%Y-%m-%dT%H:%M:%SZ')

    alleen = [s.strip() for s in os.environ.get('JL_ALLEEN', '').split(',') if s.strip()]
    if alleen:
        te_doen = [b for b in BRONNEN if b['site_id'] in alleen]
    else:
        te_doen = kies_bronnen(nu, alles=_aan('JL_ALLES'))

    print('=' * 60)
    print(f'Journalytics, ronde {ronde} (groep {groep_voor(nu) + 1} van 3)')
    print(f'{len(te_doen)} van {len(BRONNEN)} bronnen'
          + ('' if opslag.ACTIEF else ', DROOGLOOP: er wordt niets opgeslagen'))
    print('=' * 60)

    resultaten, overgeslagen, opslagfouten = [], [], []

    with BrowserSessie():
        for bron in te_doen:
            if time.monotonic() - start > MAX_SECONDEN:
                overgeslagen.append(bron['naam'])
                continue
            print(f"\n→ {bron['naam']}")
            artikelen, fout, duur = _scrape(bron)
            resultaten.append({'bron': bron, 'naam': bron['naam'], 'artikelen': artikelen,
                               'aantal': len(artikelen), 'fout': fout, 'duur': duur})
            print(f"  ✗ {fout.splitlines()[0]} ({duur:.1f}s)" if fout
                  else f"  ✓ {len(artikelen)} artikelen ({duur:.1f}s)")
            if not fout:
                opslagfout = _bewaar(ronde, bron, artikelen, None, duur)
                if opslagfout:
                    opslagfouten.append(opslagfout)
                    print(f'  ✗ {opslagfout}')

        # Tweede kans voor bronnen die mislukten, zolang er tijd over is
        for r in [r for r in resultaten if r['fout']]:
            bron = r['bron']
            if time.monotonic() - start <= MAX_SECONDEN:
                print(f"\n↻ {bron['naam']} (tweede poging)")
                vergeet_toestemming(bron['scrape_url'])
                artikelen, fout, duur = _scrape(bron)
                r.update(artikelen=artikelen, aantal=len(artikelen), fout=fout,
                         duur=r['duur'] + duur)
                print(f"  ✗ {fout.splitlines()[0]}" if fout
                      else f"  ✓ {len(artikelen)} artikelen")
            opslagfout = _bewaar(ronde, bron, r['artikelen'], r['fout'], r['duur'])
            if opslagfout:
                opslagfouten.append(opslagfout)
                print(f'  ✗ {opslagfout}')

    totaal_duur = time.monotonic() - start
    gelukt = [r for r in resultaten if not r['fout']]
    mislukt = [r for r in resultaten if r['fout']]

    try:
        opslag.rond_af(ronde, {
            'bronnen_gelukt': len(gelukt),
            'bronnen_mislukt': len(mislukt),
            'bronnen_overgeslagen': len(overgeslagen),
            'artikelen': sum(r['aantal'] for r in gelukt),
            'duur_seconden': round(totaal_duur, 1),
        })
    except opslag.OpslagFout as e:
        opslagfouten.append(str(e))
        print(f'✗ Afronden mislukt: {e}')

    verslag = _samenvatting_markdown(ronde, resultaten, overgeslagen, totaal_duur, opslagfouten)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(verslag)

    print(f"\nKlaar: {len(gelukt)} gelukt, {len(mislukt)} mislukt, "
          f"{len(overgeslagen)} overgeslagen, {totaal_duur:.0f}s")

    # De run telt als mislukt (GitHub mailt je dan) als opslaan niet lukte
    # of als meer dan de helft van de bronnen niets opleverde.
    if opslagfouten:
        return 1
    if resultaten and len(mislukt) > len(resultaten) / 2:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(run())
