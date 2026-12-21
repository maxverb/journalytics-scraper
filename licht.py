"""Een pagina ophalen zonder browser.

Bij de meeste lokale sites staat de meest-gelezen-lijst gewoon in de HTML die de server
stuurt. Dan is een browser niet nodig: één gewone aanvraag duurt een fractie van een seconde,
waar een browser er een paar nodig heeft. Dat scheelt gratis GitHub-minuten.

Lukt het zo niet (de site weigert, of de lijst staat er niet in), dan valt de scraper terug
op de browser van de ronde. Zie sites/lijst.py.
"""
import os

import requests
from bs4 import BeautifulSoup

# De scraper zegt eerlijk wie hij is.
AGENT = 'Mozilla/5.0 (compatible; Journalytics/1.0; redactiemonitor Omroep West en Rijnmond)'
TIMEOUT = float(os.environ.get('JL_LICHT_TIMEOUT', '12'))

_laatste = None


class LichtFout(Exception):
    pass


def haal(url):
    """Haalt een pagina op met een gewone aanvraag en geeft BeautifulSoup terug."""
    global _laatste
    try:
        r = requests.get(url, timeout=TIMEOUT, headers={
            'User-Agent': AGENT,
            'Accept': 'text/html,application/xhtml+xml',
            'Accept-Language': 'nl-NL,nl;q=0.9',
        })
    except requests.RequestException as e:
        raise LichtFout(f'{type(e).__name__}: {e}') from e
    if r.status_code >= 400:
        raise LichtFout(f'de site gaf code {r.status_code}')
    soup = BeautifulSoup(r.content, 'html.parser')
    titel = soup.title.get_text(strip=True) if soup.title else ''
    _laatste = {'url': url, 'eind_url': r.url, 'titel': titel,
                'html': r.content.decode(r.encoding or 'utf-8', errors='replace')}
    return soup


def laatste_pagina():
    """De laatst zonder browser opgehaalde pagina (url, eind_url, titel, html), of None."""
    return _laatste
