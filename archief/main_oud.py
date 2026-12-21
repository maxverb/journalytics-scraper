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
from sites import ad_nl, nu_nl, telegraaf_nl, rtl_nl, volkskrant_nl, trouw_nl, nrc_nl, hartvannederland_nl, fd_nl, bnr_nl, eenvandaag_nl, parool_nl, rd_nl
from sites import tubantia_nl, gelderlander_nl, destentor_nl, pzc_nl, bd_nl, ed_nl, bndestem_nl
from sites import leidschdagblad_nl
from sites import ad_gemeente
from sites import indebuurt_stad
from sites import regiogroei_omroep
from sites import omroepbrabant_nl, omroepflevoland_nl
from sites import mediahuis_krant, ndcmg_krant
from sites import rtvdordrecht_nl, wos_nl

SCRAPERS = [
    # ── Landelijk (elke 30 min) ───────────────────────────
    {'site_id': 'ad_nl',               'naam': 'AD',              'module': ad_nl,               'categorie': 'landelijk'},
    {'site_id': 'telegraaf_nl',        'naam': 'Telegraaf',       'module': telegraaf_nl,        'categorie': 'landelijk'},
    {'site_id': 'rtl_nl',              'naam': 'RTL.nl',          'module': rtl_nl,              'categorie': 'landelijk'},
    {'site_id': 'volkskrant_nl',       'naam': 'de Volkskrant',   'module': volkskrant_nl,       'categorie': 'landelijk'},
    {'site_id': 'trouw_nl',            'naam': 'Trouw',           'module': trouw_nl,            'categorie': 'landelijk'},
    {'site_id': 'parool_nl',           'naam': 'Het Parool',      'module': parool_nl,           'categorie': 'landelijk'},
    {'site_id': 'nrc_nl',              'naam': 'NRC',             'module': nrc_nl,              'categorie': 'landelijk'},
    {'site_id': 'nu_nl',               'naam': 'NU.nl',           'module': nu_nl,               'categorie': 'landelijk'},
    {'site_id': 'hartvannederland_nl', 'naam': 'Hart van Nederland', 'module': hartvannederland_nl, 'categorie': 'landelijk'},
    {'site_id': 'fd_nl',               'naam': 'FD',              'module': fd_nl,               'categorie': 'landelijk'},
    {'site_id': 'bnr_nl',              'naam': 'BNR',             'module': bnr_nl,              'categorie': 'landelijk'},
    {'site_id': 'eenvandaag_nl',       'naam': 'Eenvandaag',      'module': eenvandaag_nl,       'categorie': 'landelijk'},
    {'site_id': 'rd_nl',               'naam': 'Reformatorisch Dagblad', 'module': rd_nl,        'categorie': 'landelijk'},
    {'site_id': 'nu_nl',               'naam': 'NU.nl',           'module': nu_nl,               'categorie': 'landelijk'},
    # ── Regionaal (elke 2 uur) ────────────────────────────
    {'site_id': 'tubantia_nl',         'naam': 'Tubantia',            'module': tubantia_nl,         'categorie': 'regionaal'},
    {'site_id': 'gelderlander_nl',     'naam': 'De Gelderlander',     'module': gelderlander_nl,     'categorie': 'regionaal'},
    {'site_id': 'destentor_nl',        'naam': 'De Stentor',          'module': destentor_nl,        'categorie': 'regionaal'},
    {'site_id': 'pzc_nl',              'naam': 'PZC',                 'module': pzc_nl,              'categorie': 'regionaal'},
    {'site_id': 'bd_nl',               'naam': 'BD',                  'module': bd_nl,               'categorie': 'regionaal'},
    {'site_id': 'ed_nl',               'naam': 'ED',                  'module': ed_nl,               'categorie': 'regionaal'},
    {'site_id': 'bndestem_nl',         'naam': 'BN De Stem',          'module': bndestem_nl,         'categorie': 'regionaal'},
    {'site_id': 'leidschdagblad_nl',   'naam': 'Leidsch Dagblad',     'module': leidschdagblad_nl,   'categorie': 'regionaal'},
    # ── Mediahuis-kranten (CSS-modules React frontend) ────
    {'site_id': 'limburger_nl',        'naam': 'De Limburger',         'categorie': 'regionaal',
     'scrape_fn': mediahuis_krant.maak_scraper(
         'limburger_nl', 'De Limburger', 'https://www.limburger.nl')},
    {'site_id': 'noordhollandsdagblad_nl', 'naam': 'Noord-Hollands Dagblad', 'categorie': 'regionaal',
     'scrape_fn': mediahuis_krant.maak_scraper(
         'noordhollandsdagblad_nl', 'Noord-Hollands Dagblad', 'https://www.noordhollandsdagblad.nl')},
    {'site_id': 'haarlemsdagblad_nl',  'naam': 'Haarlems Dagblad',     'categorie': 'regionaal',
     'scrape_fn': mediahuis_krant.maak_scraper(
         'haarlemsdagblad_nl', 'Haarlems Dagblad', 'https://www.haarlemsdagblad.nl')},
    {'site_id': 'gooieneemlander_nl',  'naam': 'Gooi en Eemlander',    'categorie': 'regionaal',
     'scrape_fn': mediahuis_krant.maak_scraper(
         'gooieneemlander_nl', 'Gooi en Eemlander', 'https://www.gooieneemlander.nl')},
    # ── NDC Mediagroep-kranten (Vue/Bulma frontend) ───────
    {'site_id': 'dvhn_nl',             'naam': 'Dagblad van het Noorden', 'categorie': 'regionaal',
     'scrape_fn': ndcmg_krant.maak_scraper(
         'dvhn_nl', 'Dagblad van het Noorden', 'https://www.dvhn.nl')},
    {'site_id': 'frieschdagblad_nl',   'naam': 'Friesch Dagblad',      'categorie': 'regionaal',
     'scrape_fn': ndcmg_krant.maak_scraper(
         'frieschdagblad_nl', 'Friesch Dagblad', 'https://www.frieschdagblad.nl')},
    {'site_id': 'lc_nl',               'naam': 'Leeuwarder Courant',   'categorie': 'regionaal',
     'scrape_fn': ndcmg_krant.maak_scraper(
         'lc_nl', 'Leeuwarder Courant', 'https://www.lc.nl')},
    # ── Regionale omroepen (regiogroei-backend) ───────────
    # Rijnmond: homepage toont 8 items
    {'site_id': 'rijnmond_nl',      'naam': 'Rijnmond',       'categorie': 'regionaal',
     'scrape_fn': regiogroei_omroep.maak_scraper(
         'rijnmond_nl', 'Rijnmond', 'https://www.rijnmond.nl')},
    # Omroep West: artikel-sidebar toont 4 items (homepage slechts 3)
    {'site_id': 'omroepwest_nl',    'naam': 'Omroep West',    'categorie': 'regionaal',
     'scrape_fn': regiogroei_omroep.maak_scraper(
         'omroepwest_nl', 'Omroep West', 'https://www.omroepwest.nl',
         scrape_url='https://www.omroepwest.nl/nieuws/3315939/extra-cameratoezicht-met-oud-en-nieuw-in-delft')},
    # Omroep Zeeland: homepage toont 9 items
    {'site_id': 'omroepzeeland_nl', 'naam': 'Omroep Zeeland', 'categorie': 'regionaal',
     'scrape_fn': regiogroei_omroep.maak_scraper(
         'omroepzeeland_nl', 'Omroep Zeeland', 'https://www.omroepzeeland.nl')},
    # RTV Drenthe: artikel-sidebar toont 5 items (homepage minder)
    {'site_id': 'rtvdrenthe_nl',    'naam': 'RTV Drenthe',    'categorie': 'regionaal',
     'scrape_fn': regiogroei_omroep.maak_scraper(
         'rtvdrenthe_nl', 'RTV Drenthe', 'https://www.rtvdrenthe.nl',
         scrape_url='https://www.rtvdrenthe.nl/nieuws/18281618/overlijden-ilonka-kroner-73-laat-toekomst-twintigste-penning-ongewis-wie-krijgt-rechten-in-handen')},
    # RTV Oost: homepage toont 4 items
    {'site_id': 'oost_nl',          'naam': 'RTV Oost',       'categorie': 'regionaal',
     'scrape_fn': regiogroei_omroep.maak_scraper(
         'oost_nl', 'RTV Oost', 'https://www.oost.nl')},
    # Omroep Gelderland: homepage toont 3 items (eerste groei-wa-list = Meest gelezen)
    {'site_id': 'gld_nl',           'naam': 'Omroep Gelderland', 'categorie': 'regionaal',
     'scrape_fn': regiogroei_omroep.maak_scraper(
         'gld_nl', 'Omroep Gelderland', 'https://www.gld.nl')},
    # RTV Noord: homepage
    {'site_id': 'rtvnoord_nl',      'naam': 'RTV Noord',      'categorie': 'regionaal',
     'scrape_fn': regiogroei_omroep.maak_scraper(
         'rtvnoord_nl', 'RTV Noord', 'https://www.rtvnoord.nl')},
    # ── Overige regionale omroepen (eigen backend) ─────────
    {'site_id': 'omroepbrabant_nl',   'naam': 'Omroep Brabant',   'module': omroepbrabant_nl,   'categorie': 'regionaal'},
    {'site_id': 'omroepflevoland_nl', 'naam': 'Omroep Flevoland', 'module': omroepflevoland_nl, 'categorie': 'regionaal'},
    # ── Lokale omroepen ───────────────────────────────────
    # Den Haag FM: regiogroei-backend (zelfde structuur als Rijnmond/Oost/etc.)
    {'site_id': 'denhaagfm_nl',  'naam': 'Den Haag FM',   'categorie': 'lokaal',
     'scrape_fn': regiogroei_omroep.maak_scraper(
         'denhaagfm_nl', 'Den Haag FM', 'https://www.denhaagfm.nl')},
    # RTV Dordrecht: custom backend, 3 items
    {'site_id': 'rtvdordrecht_nl', 'naam': 'RTV Dordrecht', 'module': rtvdordrecht_nl, 'categorie': 'lokaal'},
    # WOS: dedicated /meest-gelezen pagina, Tailwind-frontend, top 10
    {'site_id': 'wos_nl',          'naam': 'WOS',           'module': wos_nl,          'categorie': 'lokaal'},
    # ── AD Zuid-Holland gemeenten ─────────────────────────
    # Regionaal (elke 2 uur): Rotterdam, Den Haag, Zoetermeer, Dordrecht
    # Lokaal (elke 4 uur): overige gemeenten
    *[
        {
            'site_id':   sid,
            'naam':      naam,
            'scrape_fn': ad_gemeente.maak_scraper(sid, naam, f'https://www.ad.nl/{slug}'),
            'categorie': cat,
        }
        for sid, naam, slug, cat in [
            # ── Regionaal ─────────────────────────────────────────────────────────
            ('ad_rotterdam',              'AD Rotterdam',              'rotterdam',              'regionaal'),
            ('ad_denhaag',                'AD Den Haag',               'den-haag',               'regionaal'),
            ('ad_zoetermeer',             'AD Zoetermeer',             'zoetermeer',             'regionaal'),
            ('ad_dordrecht',              'AD Dordrecht',              'dordrecht',              'regionaal'),
            # ── Lokaal ────────────────────────────────────────────────────────────
            ('ad_alblasserdam',           'AD Alblasserdam',           'alblasserdam',           'lokaal'),
            ('ad_alphen_aan_den_rijn',    'AD Alphen aan den Rijn',    'alphen-aan-den-rijn',    'lokaal'),
            ('ad_barendrecht',            'AD Barendrecht',            'barendrecht',            'lokaal'),
            ('ad_bodegraven_reeuwijk',    'AD Bodegraven-Reeuwijk',    'bodegraven-reeuwijk',    'lokaal'),
            ('ad_capelle_aan_den_ijssel', 'AD Capelle aan den IJssel', 'capelle-aan-den-ijssel', 'lokaal'),
            ('ad_delft',                  'AD Delft',                  'delft',                  'lokaal'),
            ('ad_goeree_overflakkee',     'AD Goeree-Overflakkee',     'goeree-overflakkee',     'lokaal'),
            ('ad_gorinchem',              'AD Gorinchem',              'gorinchem',              'lokaal'),
            ('ad_gouda',                  'AD Gouda',                  'gouda',                  'lokaal'),
            ('ad_hardinxveld_giessendam', 'AD Hardinxveld-Giessendam', 'hardinxveld-giessendam', 'lokaal'),
            ('ad_hendrik_ido_ambacht',    'AD Hendrik-Ido-Ambacht',    'hendrik-ido-ambacht',    'lokaal'),
            ('ad_hillegom',               'AD Hillegom',               'hillegom',               'lokaal'),
            ('ad_hoeksche_waard',         'AD Hoeksche Waard',         'hoeksche-waard',         'lokaal'),
            ('ad_kaag_en_braassem',       'AD Kaag en Braassem',       'kaag-en-braassem',       'lokaal'),
            ('ad_katwijk',                'AD Katwijk',                'katwijk',                'lokaal'),
            ('ad_krimpen_aan_den_ijssel', 'AD Krimpen aan den IJssel', 'krimpen-aan-den-ijssel', 'lokaal'),
            ('ad_krimpenerwaard',         'AD Krimpenerwaard',         'krimpenerwaard',         'lokaal'),
            ('ad_lansingerland',          'AD Lansingerland',          'lansingerland',          'lokaal'),
            ('ad_leiden',                 'AD Leiden',                 'leiden',                 'lokaal'),
            ('ad_leiderdorp',             'AD Leiderdorp',             'leiderdorp',             'lokaal'),
            ('ad_leidschendam_voorburg',  'AD Leidschendam-Voorburg',  'leidschendam-voorburg',  'lokaal'),
            ('ad_lisse',                  'AD Lisse',                  'lisse',                  'lokaal'),
            ('ad_maassluis',              'AD Maassluis',              'maassluis',              'lokaal'),
            ('ad_midden_delfland',        'AD Midden-Delfland',        'midden-delfland',        'lokaal'),
            ('ad_molenlanden',            'AD Molenlanden',            'molenlanden',            'lokaal'),
            ('ad_nieuwkoop',              'AD Nieuwkoop',              'nieuwkoop',              'lokaal'),
            ('ad_nissewaard',             'AD Nissewaard',             'nissewaard',             'lokaal'),
            ('ad_noordwijk',              'AD Noordwijk',              'noordwijk',              'lokaal'),
            ('ad_oegstgeest',             'AD Oegstgeest',             'oegstgeest',             'lokaal'),
            ('ad_papendrecht',            'AD Papendrecht',            'papendrecht',            'lokaal'),
            ('ad_pijnacker_nootdorp',     'AD Pijnacker-Nootdorp',     'pijnacker-nootdorp',     'lokaal'),
            ('ad_ridderkerk',             'AD Ridderkerk',             'ridderkerk',             'lokaal'),
            ('ad_rijswijk',               'AD Rijswijk',               'rijswijk',               'lokaal'),
            ('ad_schiedam',               'AD Schiedam',               'schiedam',               'lokaal'),
            ('ad_sliedrecht',             'AD Sliedrecht',             'sliedrecht',             'lokaal'),
            ('ad_teylingen',              'AD Teylingen',              'teylingen',              'lokaal'),
            ('ad_vlaardingen',            'AD Vlaardingen',            'vlaardingen',            'lokaal'),
            ('ad_voorne_aan_zee',         'AD Voorne aan Zee',         'voorne-aan-zee',         'lokaal'),
            ('ad_voorschoten',            'AD Voorschoten',            'voorschoten',            'lokaal'),
            ('ad_waddinxveen',            'AD Waddinxveen',            'waddinxveen',            'lokaal'),
            ('ad_wassenaar',              'AD Wassenaar',              'wassenaar',              'lokaal'),
            ('ad_westland',               'AD Westland',               'westland',               'lokaal'),
            ('ad_zuidplas',               'AD Zuidplas',               'zuidplas',               'lokaal'),
            ('ad_zwijndrecht',            'AD Zwijndrecht',            'zwijndrecht',            'lokaal'),
        ]
    ],
    # ── InDeBuurt steden (lokaal, elke 4 uur) ────────────────
    *[
        {
            'site_id':   f'indebuurt_{slug.replace("-", "_")}',
            'naam':      f'InDeBuurt {naam}',
            'scrape_fn': indebuurt_stad.maak_scraper(f'indebuurt_{slug.replace("-", "_")}', f'InDeBuurt {naam}', slug),
            'categorie': 'lokaal',
        }
        for naam, slug in [
            ('Almelo',          'almelo'),
            ('Amersfoort',      'amersfoort'),
            ('Amsterdam',       'amsterdam'),
            ('Apeldoorn',       'apeldoorn'),
            ('Arnhem',          'arnhem'),
            ('Bergen op Zoom',  'bergen-op-zoom'),
            ('Breda',           'breda'),
            ('Delft',           'delft'),
            ('Den Bosch',       'den-bosch'),
            ('Den Haag',        'den-haag'),
            ('Deventer',        'deventer'),
            ('Doetinchem',      'doetinchem'),
            ('Dordrecht',       'dordrecht'),
            ('Ede',             'ede'),
            ('Eindhoven',       'eindhoven'),
            ('Enschede',        'enschede'),
            ('Gouda',           'gouda'),
            ('Groningen',       'groningen'),
            ('Haarlem',         'haarlem'),
            ('Helmond',         'helmond'),
            ('Hengelo',         'hengelo'),
            ('Leiden',          'leiden'),
            ('Middelburg',      'middelburg'),
            ('Nijmegen',        'nijmegen'),
            ('Rotterdam',       'rotterdam'),
            ('Schiedam',        'schiedam'),
            ('Tilburg',         'tilburg'),
            ('Utrecht',         'utrecht'),
            ('Veenendaal',      'veenendaal'),
            ('Vlaardingen',     'vlaardingen'),
            ('Vlissingen',      'vlissingen'),
            ('Woerden',         'woerden'),
            ('Zoetermeer',      'zoetermeer'),
            ('Zwolle',          'zwolle'),
        ]
    ],
]

def te_scrapen_categorieen():
    """Bepaal welke categorieën actief zijn op basis van het huidige uur."""
    uur = datetime.now(ZoneInfo('Europe/Amsterdam')).hour
    actief = {'landelijk'}
    if uur % 2 == 0:
        actief.add('regionaal')
    if uur % 4 == 0:
        actief.add('lokaal')
    return actief

def run():
    now = datetime.now(ZoneInfo('Europe/Amsterdam'))
    # slot 0–47: elk halfuur van de dag een unieke bucket
    slot = now.hour * 2 + (1 if now.minute >= 30 else 0)
    tijdstip = now.strftime('%Y-%m-%d %H:%M AMS')
    print(f"\n{'='*50}")
    print(f"Journalytics — {tijdstip}  [slot {slot}]")
    print(f"{'='*50}")

    categorieen = te_scrapen_categorieen()
    print(f"Actieve categorieën: {', '.join(sorted(categorieen))}")
    totaal = 0

    # Bijhouden hoeveel scrapers per categorie al gezien zijn (voor bucket-toewijzing)
    cat_idx: dict[str, int] = {}

    for scraper in SCRAPERS:
        cat = scraper.get('categorie', 'landelijk')
        i = cat_idx.get(cat, 0)
        cat_idx[cat] = i + 1

        # Regionaal: 4 buckets → elke scraper draait 1× per 2 uur
        if cat == 'regionaal' and i % 4 != slot % 4:
            continue
        # Lokaal: 8 buckets → elke scraper draait 1× per 4 uur
        if cat == 'lokaal' and i % 8 != slot % 8:
            continue

        print(f"\n→ {scraper['naam']}...")
        start = time.time()
        try:
            scrape_fn = scraper.get('scrape_fn') or scraper['module'].scrape
            artikelen = scrape_fn()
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
