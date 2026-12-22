"""De regio's van Journalytics: één per regionale omroep.

De lijst zelf staat in worker/src/regios.json. Dat is de enige plek: de scraper leest hem hier,
de Worker leest hetzelfde bestand en de site vraagt de Worker welke regio's er zijn. Een omroep
toevoegen begint dus in dat bestand.

Per regio:
  id       sleutel van het bord, ook het pad op de site (journalytics.nl/west)
  naam     de naam van de omroep
  bezit    hoe de omroep in een zin heet ("wat Omroep West en Den Haag FM nog niet heeft")
  dagblad  hoe de gemeentepagina's van de dagbladen in een filter heten
  eigen    de eigen sites van de omroep, de hoofdsite eerst: site_id, naam en basis (het adres).
           Zolang deze lijst leeg is heeft de regio geen bord.

Een regio zonder bronnen in bronnen.py bestaat alleen in deze lijst: er wordt niets voor opgehaald
en de site toont hem niet.
"""
import json
import os

_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'worker', 'src', 'regios.json')

with open(_PAD, encoding='utf-8') as _f:
    REGIO_LIJST = json.load(_f)

ALLE_REGIOS = tuple(r['id'] for r in REGIO_LIJST)
PER_ID = {r['id']: r for r in REGIO_LIJST}

# Alle eigen sites, in de vorm die eigen.py gebruikt
EIGEN_SITES = [dict(site, regio=r['id']) for r in REGIO_LIJST for site in r['eigen']]


def eigen_site(site_id):
    """De gegevens van één eigen site: site_id, naam, basis en regio."""
    return next(s for s in EIGEN_SITES if s['site_id'] == site_id)
