"""Een pagina ophalen zonder browser.

Bij de meeste lokale sites staat de meest-gelezen-lijst gewoon in de HTML die de server
stuurt. Dan is een browser niet nodig: één gewone aanvraag duurt een fractie van een seconde,
waar een browser er een paar nodig heeft. Dat scheelt gratis GitHub-minuten.

Lukt het zo niet (de site weigert, of de lijst staat er niet in), dan valt de scraper terug
op de browser van de ronde. Zie sites/lijst.py.
"""
import os
import threading
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup

# De scraper zegt eerlijk wie hij is.
AGENT = 'Mozilla/5.0 (compatible; Journalytics/1.0; redactiemonitor regionale omroepen)'
TIMEOUT = float(os.environ.get('JL_LICHT_TIMEOUT', '12'))

_draad = threading.local()      # de laatst opgehaalde pagina, per draad van de ronde (tegelijk.py)


class LichtFout(Exception):
    pass


def haal(url):
    """Haalt een pagina op met een gewone aanvraag en geeft BeautifulSoup terug."""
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
    _draad.laatste = {'url': url, 'eind_url': r.url, 'titel': titel,
                      'html': r.content.decode(r.encoding or 'utf-8', errors='replace')}
    return soup


def laatste_pagina():
    """De laatst zonder browser opgehaalde pagina (url, eind_url, titel, html), of None."""
    return getattr(_draad, 'laatste', None)


# Sites waar de lichte weg deze ronde niets opleverde (bijvoorbeeld een toestemmingspagina).
# Voor de rest van de ronde gaan die meteen met de browser.
_geen_zin = set()


def probeer(url, bruikbaar):
    """Probeert een pagina zonder browser. Geeft de BeautifulSoup terug als `bruikbaar(soup)`
    waar is, anders None. Levert een site een onbruikbare pagina of een fout, dan wordt het
    voor die site deze ronde niet opnieuw geprobeerd."""
    domein = urlsplit(url).netloc
    if domein in _geen_zin:
        return None
    try:
        soup = haal(url)
    except LichtFout as e:
        print(f'  Zonder browser lukt {domein} niet ({e}); verder met de browser')
        _geen_zin.add(domein)
        return None
    if bruikbaar(soup):
        return soup
    _geen_zin.add(domein)
    return None


def begin_ronde():
    _geen_zin.clear()
