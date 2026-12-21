"""Verzamelt álle artikelen die op de eigen sites staan, niet alleen de meest gelezen.

Dat is nodig voor "wat wij missen": pas als we weten wat wij zelf gepubliceerd hebben, kunnen
we zeggen welk verhaal van een concurrent bij ons ontbreekt.

Twee bronnen, die elkaar aanvullen:
  1. de nieuwsfeed van de site (RSS), als die bestaat. Kost geen browser en geeft de
     publicatietijd erbij;
  2. alle artikellinks op de voorpagina. Die pagina is voor de meest-gelezen-lijst meestal al
     opgehaald, dus dit kost bijna niets extra.

Mislukt hier iets, dan gaat de ronde gewoon door: de meest-gelezen-lijsten zijn belangrijker.
"""
import re
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime
from urllib.parse import unquote, urljoin, urlparse

import requests

from cleaning import verwerk_titel

EIGEN_SITES = [
    {'site_id': 'omroepwest_nl', 'naam': 'Omroep West', 'regio': 'west',
     'basis': 'https://www.omroepwest.nl'},
    {'site_id': 'denhaagfm_nl', 'naam': 'Den Haag FM', 'regio': 'west',
     'basis': 'https://www.denhaagfm.nl'},
    {'site_id': 'rijnmond_nl', 'naam': 'Rijnmond', 'regio': 'rijnmond',
     'basis': 'https://www.rijnmond.nl'},
    {'site_id': 'rtvutrecht_nl', 'naam': 'RTV Utrecht', 'regio': 'utrecht',
     'basis': 'https://www.rtvutrecht.nl'},
    {'site_id': 'gld_nl', 'naam': 'Omroep Gelderland', 'regio': 'gelderland',
     'basis': 'https://www.gld.nl'},
    {'site_id': 'oost_nl', 'naam': 'RTV Oost', 'regio': 'oost', 'basis': 'https://www.oost.nl'},
    # Omroep Flevoland heeft een eigen platform zonder nieuwsfeed: alleen de voorpagina telt
    {'site_id': 'omroepflevoland_nl', 'naam': 'Omroep Flevoland', 'regio': 'flevoland',
     'basis': 'https://www.omroepflevoland.nl'},
]

FEED_PADEN = ('/rss/index.xml', '/rss', '/feed')

# Een artikeladres op deze sites: /rubriek/1234567/kop-van-het-artikel. Bij Omroep Flevoland
# staan er ook leestekens in het laatste stuk (een dubbele punt, een gecodeerde apostrof).
_ARTIKEL = re.compile(r'^/([a-z0-9-]+)/(\d{5,})/([^/?#]+)/?$')
# Rubrieken die geen nieuwsartikelen zijn (uitzendingen en dergelijke)
_GEEN_NIEUWS = frozenset({'tv', 'radio', 'gemist', 'uitzending', 'uitzendingen', 'programma',
                          'programmas', 'podcast', 'podcasts', 'media', 'video', 'live', 'gids'})
_MIN_TITEL = 12
_AGENT = 'Mozilla/5.0 (compatible; Journalytics; redactiemonitor Omroep West en Rijnmond)'

# Pagina's die een andere scraper deze ronde al ophaalde: site_id → BeautifulSoup
_paginas = {}


def onthoud_pagina(site_id, soup, pagina_url):
    """Wordt door de meest-gelezen-scraper aangeroepen, zodat de pagina niet twee keer hoeft."""
    _paginas[site_id] = (soup, pagina_url)


def vergeet_paginas():
    _paginas.clear()


def _artikel(site, url, titel, publicatie_tijd=None):
    delen = urlparse(url)
    if delen.netloc.replace('www.', '') != urlparse(site['basis']).netloc.replace('www.', ''):
        return None
    m = _ARTIKEL.match(delen.path)
    if not m or m.group(1) in _GEEN_NIEUWS:
        return None
    titel = verwerk_titel(titel or '')
    if len(titel) < _MIN_TITEL:
        # Geen bruikbare kop bij de link: neem de woorden uit het adres
        titel = re.sub(r'[^\w ]+', ' ', unquote(m.group(3)).replace('-', ' ')).strip().capitalize()
        if len(titel) < _MIN_TITEL:
            return None
    sectie = m.group(1)
    return {
        'url': f"{site['basis']}{delen.path.rstrip('/')}",
        'titel': titel,
        'publisher_id': m.group(2),
        'sectie': None if sectie == 'nieuws' else sectie,
        'publicatie_tijd': publicatie_tijd,
    }


def uit_pagina(site, soup, pagina_url):
    """Alle artikellinks op een pagina van de eigen site. Per artikel de langste nette kop."""
    gevonden = {}
    for link in soup.find_all('a', href=True):
        url = urljoin(pagina_url, link['href'])
        kop = link.find(['h1', 'h2', 'h3', 'h4', 'h5']) or link.find(class_=re.compile('title'))
        titel = (kop or link).get_text(' ', strip=True)
        a = _artikel(site, url, re.sub(r'\s+', ' ', titel))
        if not a:
            continue
        eerder = gevonden.get(a['publisher_id'])
        echte_kop = bool(kop)
        if eerder is None or (echte_kop and not eerder[1]) or \
                (echte_kop == eerder[1] and len(a['titel']) > len(eerder[0]['titel'])):
            gevonden[a['publisher_id']] = (a, echte_kop)
    return [a for a, _ in gevonden.values()]


def _feedtijd(tekst):
    try:
        return parsedate_to_datetime(tekst).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    except (TypeError, ValueError, AttributeError):
        return None


def lees_feed(site, xml):
    """Leest een RSS-feed. Geeft een lege lijst als het geen (bruikbare) feed is."""
    try:
        wortel = ET.fromstring(xml)
    except ET.ParseError:
        return []
    uit = []
    for item in wortel.iter('item'):
        link = (item.findtext('link') or '').strip()
        titel = (item.findtext('title') or '').strip()
        a = _artikel(site, link, titel, _feedtijd(item.findtext('pubDate')))
        if a:
            uit.append(a)
    return uit


def uit_feed(site):
    for pad in FEED_PADEN:
        try:
            r = requests.get(site['basis'] + pad, timeout=10, headers={'User-Agent': _AGENT})
        except requests.RequestException:
            continue
        if r.ok and r.content[:200].lstrip().startswith(b'<'):
            artikelen = lees_feed(site, r.content)
            if artikelen:
                return artikelen
    return []


def verzamel(site, haal_pagina=None):
    """Alle artikelen die nu op een eigen site te vinden zijn. `haal_pagina(url)` haalt een
    pagina op met de browser en geeft een BeautifulSoup terug; zonder die functie wordt alleen
    gebruikt wat al opgehaald was."""
    perid = {}
    bronnen = []

    feed = uit_feed(site)
    if feed:
        bronnen.append(f'feed {len(feed)}')
    for a in feed:
        perid[a['publisher_id']] = a

    bewaard = _paginas.get(site['site_id'])
    is_voorpagina = bool(bewaard) and urlparse(bewaard[1]).path.strip('/') == ''
    paginas = [bewaard] if bewaard else []
    # De voorpagina erbij halen als we die nog niet hebben en de feed weinig opleverde
    if haal_pagina and not is_voorpagina and len(feed) < 15:
        try:
            paginas.append((haal_pagina(site['basis']), site['basis']))
        except Exception as e:      # de browser kan van alles gooien; dit mag de ronde niet breken
            print(f"  Voorpagina van {site['naam']} ophalen lukte niet: {type(e).__name__}: {e}")
    for soup, pagina_url in paginas:
        gevonden = uit_pagina(site, soup, pagina_url)
        bronnen.append(f'pagina {len(gevonden)}')
        for a in gevonden:
            if a['publisher_id'] in perid:
                continue            # de feed weet de publicatietijd, die gaat voor
            perid[a['publisher_id']] = a

    print(f"  {site['naam']}: {len(perid)} eigen artikelen ({', '.join(bronnen) or 'niets gevonden'})")
    return list(perid.values())
