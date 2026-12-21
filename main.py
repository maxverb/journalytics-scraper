import os
import sys
import subprocess
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

load_dotenv()

from db import db_insert, db_get, db_update

def installeer_browser():
    print("  Browser installeren...")
    subprocess.run(["playwright", "install", "chromium"], check=True)
    subprocess.run(["playwright", "install-deps", "chromium"], check=True)
    print("  ✓ Browser klaar")

def nu():
    return datetime.now(ZoneInfo('Europe/Amsterdam')).isoformat()

def sla_op(artikelen):
    if not artikelen:
        return 0
    opgeslagen = 0
    tijdstip = nu()

    for artikel in artikelen:
        try:
            bestaand = []
            if artikel.get('publisher_id'):
                bestaand = db_get('artikelen', {
                    'publisher_id': artikel['publisher_id'],
                    'uitgever': artikel['uitgever']
                })
            if not bestaand:
                bestaand = db_get('artikelen', {'url': artikel['url']})

            if bestaand and isinstance(bestaand, list) and len(bestaand) > 0:
                artikel_id = bestaand[0]['id']
                db_update('artikelen', {'id': artikel_id}, {
                    'laatste_gezien':   tijdstip,
                    'titel':            artikel['titel'],
                    'premium':          artikel['premium'],
                    'sectie':           artikel['sectie'],
                    'publisher_id':     artikel.get('publisher_id'),
                    'publicatie_tijd':  artikel.get('publicatie_tijd'),
                    'uitgever':         artikel['uitgever'],
                    'aantal_keren_gezien': bestaand[0].get('aantal_keren_gezien', 1) + 1,
                })
            else:
                nieuw = db_insert('artikelen', {
                    'url':             artikel['url'],
                    'titel':           artikel['titel'],
                    'site_id':         artikel['site_id'],
                    'uitgever':        artikel['uitgever'],
                    'publisher_id':    artikel.get('publisher_id'),
                    'premium':         artikel['premium'],
                    'publicatie_tijd': artikel.get('publicatie_tijd'),
                    'sectie':          artikel.get('sectie'),
                    'eerste_gezien':   tijdstip,
                    'laatste_gezien':  tijdstip,
                })
                artikel_id = nieuw[0]['id']

            db_insert('posities', {
                'artikel_id':     artikel_id,
                'site_id':        artikel['site_id'],
                'collectie_id':   artikel['collectie_id'],
                'collectie_type': artikel['collectie_type'],
                'positie':        artikel['positie'],
                'tijdstip':       tijdstip,
                'scrape_url':     artikel['scrape_url'],
            })
            opgeslagen += 1
        except Exception as e:
            print(f"  ✗ Opslaan: {e}")

    return opgeslagen

def log_run(site_id, succes, aantal, foutmelding=None, duur=0):
    try:
        db_insert('scrape_log', {
            'site_id':       site_id,
            'succes':        succes,
            'aantal_gevonden': aantal,
            'foutmelding':   foutmelding,
            'duur_seconden': duur,
        })
    except:
        pass

# ── Registreer sites hier ────────────────────────────────
from sites import ad_nl, nu_nl, telegraaf_nl, rtl_nl, volkskrant_nl, trouw_nl, nrc_nl, hartvannederland_nl, fd_nl, bnr_nl, eenvandaag_nl, parool_nl
from sites import tubantia_nl, gelderlander_nl, destentor_nl, pzc_nl, bd_nl, ed_nl, bndestem_nl

SCRAPERS = [
    # ── Landelijk (elke 30 min) ───────────────────────────
    {'site_id': 'ad_nl',               'naam': 'AD',              'module': ad_nl,               'categorie': 'landelijk'},
    {'site_id': 'nu_nl',               'naam': 'NU.nl',           'module': nu_nl,               'categorie': 'landelijk'},
    {'site_id': 'telegraaf_nl',        'naam': 'Telegraaf',       'module': telegraaf_nl,        'categorie': 'landelijk'},
    {'site_id': 'rtl_nl',              'naam': 'RTL.nl',          'module': rtl_nl,              'categorie': 'landelijk'},
    {'site_id': 'volkskrant_nl',       'naam': 'de Volkskrant',   'module': volkskrant_nl,       'categorie': 'landelijk'},
    {'site_id': 'trouw_nl',            'naam': 'Trouw',           'module': trouw_nl,            'categorie': 'landelijk'},
    {'site_id': 'parool_nl',           'naam': 'Het Parool',      'module': parool_nl,           'categorie': 'landelijk'},
    {'site_id': 'nrc_nl',              'naam': 'NRC',             'module': nrc_nl,              'categorie': 'landelijk'},
    {'site_id': 'hartvannederland_nl', 'naam': 'Hart van Nederland', 'module': hartvannederland_nl, 'categorie': 'landelijk'},
    {'site_id': 'fd_nl',               'naam': 'FD',              'module': fd_nl,               'categorie': 'landelijk'},
    {'site_id': 'bnr_nl',              'naam': 'BNR',             'module': bnr_nl,              'categorie': 'landelijk'},
    {'site_id': 'eenvandaag_nl',       'naam': 'Eenvandaag',      'module': eenvandaag_nl,       'categorie': 'landelijk'},
    # ── Regionaal (elke 2 uur) ────────────────────────────
    {'site_id': 'tubantia_nl',         'naam': 'Tubantia',        'module': tubantia_nl,         'categorie': 'regionaal'},
    {'site_id': 'gelderlander_nl',     'naam': 'De Gelderlander', 'module': gelderlander_nl,     'categorie': 'regionaal'},
    {'site_id': 'destentor_nl',        'naam': 'De Stentor',      'module': destentor_nl,        'categorie': 'regionaal'},
    {'site_id': 'pzc_nl',              'naam': 'PZC',             'module': pzc_nl,              'categorie': 'regionaal'},
    {'site_id': 'bd_nl',               'naam': 'BD',              'module': bd_nl,               'categorie': 'regionaal'},
    {'site_id': 'ed_nl',               'naam': 'ED',              'module': ed_nl,               'categorie': 'regionaal'},
    {'site_id': 'bndestem_nl',         'naam': 'BN De Stem',      'module': bndestem_nl,         'categorie': 'regionaal'},
]

def te_scrapen_categorieen():
    """Bepaal welke categorieën deze run actief zijn op basis van het huidige uur."""
    uur = datetime.now(ZoneInfo('Europe/Amsterdam')).hour
    actief = {'landelijk'}
    if uur % 2 == 0:
        actief.add('regionaal')
    if uur % 4 == 0:
        actief.add('lokaal')
    return actief

def run():
    tijdstip = datetime.now(ZoneInfo('Europe/Amsterdam')).strftime('%Y-%m-%d %H:%M AMS')
    print(f"\n{'='*50}")
    print(f"Journalytics — {tijdstip}")
    print(f"{'='*50}")

    categorieen = te_scrapen_categorieen()
    print(f"Actieve categorieën: {', '.join(sorted(categorieen))}")
    totaal = 0

    for scraper in SCRAPERS:
        if scraper.get('categorie', 'landelijk') not in categorieen:
            continue
        print(f"\n→ {scraper['naam']}...")
        start = time.time()
        try:
            artikelen = scraper['module'].scrape()
            duur = round(time.time() - start, 2)
            if artikelen:
                opgeslagen = sla_op(artikelen)
                totaal += opgeslagen
                log_run(scraper['site_id'], True, opgeslagen, duur=duur)
                print(f"  ✓ {opgeslagen} opgeslagen ({duur}s)")
            else:
                log_run(scraper['site_id'], False, 0, "Niets gevonden", duur=duur)
        except Exception as e:
            duur = round(time.time() - start, 2)
            log_run(scraper['site_id'], False, 0, str(e), duur=duur)
            print(f"  ✗ FOUT: {e}")

    print(f"\nKlaar — {totaal} items\n")

if __name__ == '__main__':
    installeer_browser()
    run()
