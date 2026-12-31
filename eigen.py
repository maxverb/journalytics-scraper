"""Verzamelt álle artikelen die op de eigen sites staan, niet alleen de meest gelezen.

Dat is nodig voor "wat wij missen": pas als we weten wat wij zelf gepubliceerd hebben, kunnen
we zeggen welk verhaal van een concurrent bij ons ontbreekt.

Twee bronnen, die elkaar aanvullen:
  1. de nieuwsfeed van de site (RSS of Atom), als die bestaat. Kost geen browser en geeft de
     publicatietijd erbij, en meestal ook de intro en de rubrieken of trefwoorden;
  2. alle artikellinks op de hele voorpagina, bij elke omroep en elke ronde. Die pagina is voor de
     meest-gelezen-lijst vaak al opgehaald; anders is het één lichte aanvraag extra.

De intro en de trefwoorden zijn er voor de vergelijking (koppelen.py). Een concurrent kopt
hetzelfde nieuws vaak anders dan wij; in onze intro staan de naam, de plaats en het onderwerp
meestal wel. Heeft een artikel geen intro (de omroep heeft geen feed, of de feed geeft alleen
koppen), dan leest de scraper hem van de artikelpagina zelf: de beschrijving die elke nieuwssite
voor zoekmachines en sociale media in de pagina zet. Dat werkt voor elk platform. Het zijn een
paar lichte aanvragen per ronde, alleen bij de eigen sites en alleen voor nieuwe artikelen.

Een nieuwe omroep: zet zijn site in worker/src/regios.json. De feed wordt gezocht op de bekende
adressen en anders via de verwijzing op de voorpagina. Staat hij ergens anders, zet het adres dan
bij de site als "feed". Met "paginas" geef je pagina's op die er altijd bij
moeten, ook als de feed genoeg oplevert: bij Omrop Fryslân de Nederlandse voorpagina, omdat een
Friese kop slecht te vergelijken is met een Nederlandse. De proefronde laat per omroep zien wat er
gevonden wordt.

Een omroep zonder meest-gelezen-lijst (Omrop Fryslân) staat alleen in regios.json en niet in
bronnen.py. Zijn artikelen doen dan gewoon mee in de vergelijking, maar er is geen blok van.

Mislukt hier iets, dan gaat de ronde gewoon door: de meest-gelezen-lijsten zijn belangrijker.
"""
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

import regios
from cleaning import verwerk_titel

# De eigen sites van alle omroepen: site_id, naam, regio en basis (het adres). Ze staan in
# regios.json. Omroep Flevoland heeft een eigen platform zonder RSS: daar staan de artikelen in een
# sitemap per week.
EIGEN_SITES = regios.EIGEN_SITES

FEED_PADEN = ('/rss/index.xml', '/rss', '/feed')

# Hoeveel van de intro bewaard wordt (tekens) en hoeveel trefwoorden. Twee, drie zinnen zijn
# genoeg: daarin staan wie, wat en waar.
INTRO_MAX = 300
TREFWOORDEN_MAX = 10
# Hooguit zoveel artikelpagina's per site per ronde om een ontbrekende intro op te halen
PAGINA_MAX = 12
# Vraagt een site in robots.txt om een pauze tussen aanvragen ("pauze" in regios.json, in seconden),
# dan houdt de scraper zich daaraan en leest hij minder artikelpagina's, zodat de ronde niet vastloopt.
# Meestal zijn het er nul tot drie; alleen als er iets in te halen is worden het er zoveel (een minuut).
PAGINA_MAX_PAUZE = 8

# Een artikeladres op deze sites: /rubriek/1234567/kop-van-het-artikel. Bij Omroep Flevoland
# staan er ook leestekens in het laatste stuk (een dubbele punt, een gecodeerde apostrof).
# Omrop Fryslân heeft de taal ervoor staan: /fy/nijs/19057389/kop en /nl/nieuws/19057443/kop.
_ARTIKEL = re.compile(r'^/(?:(?:fy|nl)/)?([a-z0-9-]+)/(\d{5,})/([^/?#]+)/?$')
# Rubrieken die alleen "nieuws" betekenen
_ALGEMEEN = frozenset({'nieuws', 'nijs', 'artikelen'})
# Rubrieken die geen nieuwsartikelen zijn (uitzendingen en dergelijke)
_GEEN_NIEUWS = frozenset({'tv', 'radio', 'gemist', 'uitzending', 'uitzendingen', 'programma',
                          'programmas', 'podcast', 'podcasts', 'media', 'video', 'live', 'gids'})
_MIN_TITEL = 12
_AGENT = 'Mozilla/5.0 (compatible; Journalytics/1.0; redactiemonitor regionale omroepen)'

# Pagina's die een andere scraper deze ronde al ophaalde: site_id → BeautifulSoup
_paginas = {}


def onthoud_pagina(site_id, soup, pagina_url):
    """Wordt door de meest-gelezen-scraper aangeroepen, zodat de pagina niet twee keer hoeft."""
    _paginas[site_id] = (soup, pagina_url)


def vergeet_paginas():
    _paginas.clear()


_LANG_GETAL = re.compile(r'\d{5,}')


def _artikel(site, url, titel, publicatie_tijd=None, uit_feed=False):
    """Maakt van een link een eigen artikel, of None als het geen artikel is. Een link op de
    voorpagina moet de vorm van een artikeladres hebben (/rubriek/1234567/kop): alleen zo is een
    artikel van een menuknop te onderscheiden. Wat in de eigen feed staat is altijd een artikel,
    welke vorm het adres ook heeft. Zo werkt de feed ook bij een omroep op een ander platform."""
    delen = urlparse(url)
    if delen.netloc.replace('www.', '') != urlparse(site['basis']).netloc.replace('www.', ''):
        return None
    pad = delen.path.rstrip('/')
    m = _ARTIKEL.match(delen.path)
    if m:
        sectie, eigen_id, staart = m.group(1), m.group(2), m.group(3)
    elif uit_feed and pad:
        stukken = [s for s in pad.split('/') if s]
        sectie = stukken[0].lower() if len(stukken) > 1 and not stukken[0].isdigit() else None
        nummer = _LANG_GETAL.search(pad)
        eigen_id = nummer.group(0) if nummer else pad[-180:]
        staart = stukken[-1]
    else:
        return None
    if sectie in _GEEN_NIEUWS:
        return None
    titel = verwerk_titel(titel or '')
    if len(titel) < _MIN_TITEL:
        # Geen bruikbare kop bij de link: neem de woorden uit het adres
        titel = re.sub(r'[^\w ]+', ' ', unquote(staart).replace('-', ' ')).strip().capitalize()
        if len(titel) < _MIN_TITEL:
            return None
    return {
        'url': f"{site['basis']}{pad}",
        'titel': titel,
        'publisher_id': eigen_id,
        'sectie': None if sectie in _ALGEMEEN else sectie,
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
    """Het tijdstip uit een feed: de vorm van RSS ("Thu, 24 Dec 2026 10:00:00 +0100") of van
    Atom ("2026-12-24T10:00:00+01:00")."""
    tekst = (tekst or '').strip()
    if not tekst:
        return None
    try:
        t = parsedate_to_datetime(tekst)
    except (TypeError, ValueError, AttributeError):
        try:
            t = datetime.fromisoformat(tekst.replace('Z', '+00:00'))
        except ValueError:
            return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def platte_tekst(tekst):
    """Tekst zonder opmaak: geen HTML, geen dubbele spaties."""
    tekst = tekst or ''
    if '<' in tekst or '&' in tekst:
        tekst = BeautifulSoup(unescape(tekst), 'html.parser').get_text(' ')
    return re.sub(r'\s+', ' ', tekst).strip()


def maak_intro(tekst, titel=''):
    """De eerste zinnen van een beschrijving, hooguit INTRO_MAX tekens. Geeft '' als er niets
    bruikbaars staat: te kort, of alleen de kop nog een keer."""
    tekst = platte_tekst(tekst)
    kaal = lambda t: re.sub(r'\W+', ' ', (t or '').lower()).strip()
    if len(tekst) < 25 or kaal(tekst) == kaal(titel):
        return ''
    if len(tekst) > INTRO_MAX:
        knip = tekst[:INTRO_MAX]
        zin = max(knip.rfind('. '), knip.rfind('! '), knip.rfind('? '))
        tekst = knip[:zin + 1] if zin >= INTRO_MAX * 0.5 else knip[:knip.rfind(' ')] if ' ' in knip else knip
    return tekst.strip()


def maak_trefwoorden(waarden):
    """Rubrieken en trefwoorden als nette lijst zonder dubbelen, hooguit TREFWOORDEN_MAX."""
    uit, gezien = [], set()
    for w in waarden or []:
        for deel in re.split(r'[,;|]', platte_tekst(str(w))):
            deel = deel.strip()
            if 2 <= len(deel) <= 60 and deel.lower() not in gezien and deel.lower() != 'nieuws':
                gezien.add(deel.lower())
                uit.append(deel)
    return uit[:TREFWOORDEN_MAX]


def _lokaal(element):
    """De naam van een XML-element zonder zijn naamruimte: 'encoded' voor content:encoded."""
    return element.tag.rsplit('}', 1)[-1].lower() if isinstance(element.tag, str) else ''


def lees_feed(site, xml):
    """Leest een nieuwsfeed: RSS, Atom of een nieuws-sitemap (sitemap-news.xml, met per artikel het
    adres, de kop en de tijd, maar zonder intro). Geeft een lege lijst als het geen (bruikbare) feed is.
    Per artikel: adres, kop, tijd, en als de feed ze geeft de intro en de trefwoorden."""
    try:
        wortel = ET.fromstring(xml)
    except ET.ParseError:
        return []
    uit = []
    for item in wortel.iter():
        if _lokaal(item) not in ('item', 'entry', 'url'):
            continue
        veld, links, trefwoorden = {}, [], []
        # In een nieuws-sitemap staan de kop en de tijd een laag dieper, in news:news
        for kind in item.iter() if _lokaal(item) == 'url' else item:
            naam = _lokaal(kind)
            tekst = (kind.text or '').strip()
            if naam == 'loc' and not links and tekst:
                links.append(tekst)
            elif naam == 'publication_date' and tekst:
                veld['published'] = tekst
            elif naam == 'link':
                # RSS: het adres als tekst. Atom: in het attribuut href, en alleen de gewone link
                if kind.get('href') and kind.get('rel', 'alternate') == 'alternate':
                    links.insert(0, kind.get('href').strip())
                elif tekst:
                    links.append(tekst)
            elif naam in ('category', 'subject'):
                trefwoorden.append(kind.get('term') or tekst)
            elif naam in ('title', 'description', 'summary', 'encoded', 'content', 'pubdate', 'published',
                          'updated', 'date', 'guid', 'id') and naam not in veld and tekst:
                veld[naam] = tekst
        link = links[0] if links else next((veld[k] for k in ('guid', 'id') if veld.get(k, '').startswith('http')), '')
        a = _artikel(site, link, veld.get('title', ''), uit_feed=True, publicatie_tijd=_feedtijd(
            veld.get('pubdate') or veld.get('published') or veld.get('date') or veld.get('updated')))
        if not a:
            continue
        a['intro'] = (maak_intro(veld.get('description') or veld.get('summary'), a['titel'])
                      or maak_intro(veld.get('encoded') or veld.get('content'), a['titel']))
        a['trefwoorden'] = maak_trefwoorden(trefwoorden)
        uit.append(a)
    return uit


def _feed_op_pagina(soup, pagina_url):
    """Het adres van de feed zoals de pagina er zelf naar verwijst (link rel="alternate")."""
    for link in soup.find_all('link', href=True):
        soort = (link.get('type') or '').lower()
        rel = ' '.join(link.get('rel') or []).lower() if isinstance(link.get('rel'), list) else str(link.get('rel') or '').lower()
        if 'alternate' in rel and ('rss' in soort or 'atom' in soort):
            return urljoin(pagina_url, link['href'])
    return None


# Per site het moment van de laatste aanvraag hier, voor de sites die om een pauze vragen
_laatste_aanvraag = {}


def _wacht(site):
    """Wacht zo nodig tot de pauze van de site om is."""
    pauze = site.get('pauze')
    if not pauze:
        return
    vorige = _laatste_aanvraag.get(site['site_id'])
    if vorige is not None:
        time.sleep(max(0, pauze - (time.monotonic() - vorige)))
    _laatste_aanvraag[site['site_id']] = time.monotonic()


def _haal_feed(site, adres):
    _wacht(site)
    try:
        r = requests.get(adres, timeout=10, headers={'User-Agent': _AGENT})
    except requests.RequestException:
        return []
    if not r.ok or not r.content[:200].lstrip().startswith(b'<'):
        return []
    # Flevoland schrijft de tekencodering als "UTF_8"; die naam kent de XML-lezer niet
    xml = r.content.replace(b'encoding="UTF_8"', b'encoding="UTF-8"', 1)
    weken = _weekbestanden(adres, xml)
    if weken:
        return _nieuwste(a for week in weken for a in _haal_feed(site, week))
    return lees_feed(site, xml)


# Hoeveel artikelen uit een sitemap per week meegaan: evenveel als de feed van de andere omroepen geeft
SITEMAP_MAX = 50
_WEEK = re.compile(r'/week/(\d{4})_(\d{1,2})\.xml$')


def _weekbestanden(adres, xml):
    """Omroep Flevoland heeft een overzicht van sitemaps, één per week. Geeft de adressen van de
    twee nieuwste weken (op maandagochtend is de nieuwste nog bijna leeg), of een lege lijst als
    dit geen overzicht is. In het overzicht staat het adres zonder https ervoor."""
    try:
        wortel = ET.fromstring(xml)
    except ET.ParseError:
        return []
    if _lokaal(wortel) != 'sitemapindex':
        return []
    weken = {}
    for loc in wortel.iter():
        m = _WEEK.search((loc.text or '').strip()) if _lokaal(loc) == 'loc' else None
        if m:
            pad = re.sub(r'^(?:https?:)?(?://)?[^/]+', '', loc.text.strip())
            weken[int(m.group(1)), int(m.group(2))] = urljoin(adres, pad)
    return [weken[w] for w in sorted(weken)[-2:]]


def _nieuwste(artikelen):
    """De nieuwste artikelen, zonder die met een tijd in de toekomst: in de sitemap van Flevoland
    staan ook artikelen die nog moeten verschijnen."""
    nu = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    uit = [a for a in artikelen if (a.get('publicatie_tijd') or '') <= nu]
    return sorted(uit, key=lambda a: a.get('publicatie_tijd') or '', reverse=True)[:SITEMAP_MAX]


# Waar de feed van een site deze ronde gevonden is, voor het verslag van de proefronde
feed_adres = {}


def uit_feed(site, pagina=None):
    """De artikelen uit de feed van de site. Eerst het adres dat bij de site is opgegeven
    ("feed" in regios.json), dan de bekende adressen, dan waar de voorpagina zelf naar verwijst."""
    adressen = ([site['feed']] if site.get('feed') else []) + [site['basis'] + pad for pad in FEED_PADEN]
    for adres in adressen:
        artikelen = _haal_feed(site, adres)
        if artikelen:
            feed_adres[site['site_id']] = adres
            return artikelen
    if pagina:
        verwezen = _feed_op_pagina(*pagina)
        basis = urlparse(site['basis']).netloc.replace('www.', '')
        if verwezen and verwezen not in adressen and urlparse(verwezen).netloc.replace('www.', '') == basis:
            artikelen = _haal_feed(site, verwezen)
            if artikelen:
                feed_adres[site['site_id']] = verwezen
                return artikelen
    feed_adres.pop(site['site_id'], None)
    return []


# ---------- de intro van de artikelpagina zelf ----------

_ARTIKELSOORTEN = ('newsarticle', 'article', 'reportagenewsarticle', 'liveblogposting', 'blogposting')


def _json_ld(soup):
    """De gegevens die een pagina over zichzelf meegeeft (schema.org), voor zover het een artikel is."""
    for blok in soup.find_all('script', type=re.compile('ld\\+json', re.I)):
        try:
            data = json.loads(blok.string or blok.get_text() or '')
        except (ValueError, TypeError):
            continue
        stapel = data if isinstance(data, list) else [data]
        while stapel:
            d = stapel.pop()
            if not isinstance(d, dict):
                continue
            if isinstance(d.get('@graph'), list):
                stapel.extend(d['@graph'])
            soort = d.get('@type')
            soorten = [str(x).lower() for x in (soort if isinstance(soort, list) else [soort]) if x]
            if any(x in _ARTIKELSOORTEN for x in soorten):
                return d
    return {}


# De eerste alinea's van het artikel zelf, op het platform van NH en AT5. De klassenamen hebben een
# wisselend achtervoegsel.
_ALINEAS = '[class*="article-block_intro"], [class*="article-block_text"]'


def _begin_van_artikel(soup):
    return ' '.join(b.get_text(' ', strip=True) for b in soup.select(_ALINEAS, limit=2))


def lees_artikelpagina(html, titel='', algemeen=''):
    """De intro en de trefwoorden uit een artikelpagina: de beschrijving die de site voor
    zoekmachines en sociale media in de pagina zet. `algemeen` is de beschrijving van de
    voorpagina: staat die ook op het artikel, dan is het de slogan van de site en geen intro.
    Bij NH en AT5 is het begin van de tekst zelf de intro: AT5 zet in de beschrijving alleen de kop nog
    een keer, en bij NH staan er soms aantekeningen van een schrijfhulp in plaats van een beschrijving."""
    soup = html if isinstance(html, BeautifulSoup) else BeautifulSoup(html, 'html.parser')
    meta = {}
    tags = []
    for m in soup.find_all('meta'):
        naam = (m.get('property') or m.get('name') or '').lower()
        inhoud = (m.get('content') or '').strip()
        if not naam or not inhoud:
            continue
        if naam == 'article:tag':
            tags.append(inhoud)
        elif naam not in meta:
            meta[naam] = inhoud
    ld = _json_ld(soup)
    kandidaten = [ld.get('description'), meta.get('og:description'), meta.get('description'), meta.get('twitter:description')]
    kaal = lambda t: re.sub(r'\W+', ' ', platte_tekst(t or '').lower()).strip()
    intro = maak_intro(_begin_van_artikel(soup), titel)
    for k in [] if intro else kandidaten:
        if not isinstance(k, str) or (algemeen and kaal(k) == kaal(algemeen)):
            continue
        intro = maak_intro(k, titel)
        if intro:
            break
    if not intro and isinstance(ld.get('articleBody'), str):
        intro = maak_intro(ld['articleBody'], titel)
    sleutelwoorden = ld.get('keywords')
    if isinstance(sleutelwoorden, str):
        sleutelwoorden = [sleutelwoorden]
    waarden = tags + list(sleutelwoorden or []) + [meta.get('news_keywords') or meta.get('keywords') or '']
    waarden += [ld.get('articleSection') if isinstance(ld.get('articleSection'), str) else '', meta.get('article:section') or '']
    return {'intro': intro, 'trefwoorden': maak_trefwoorden([w for w in waarden if isinstance(w, str)])}


def algemene_beschrijving(site):
    """De beschrijving van de voorpagina, als die deze ronde al is opgehaald."""
    bewaard = _paginas.get(site['site_id'])
    if not bewaard:
        return ''
    m = bewaard[0].find('meta', attrs={'name': 'description'}) or bewaard[0].find('meta', attrs={'property': 'og:description'})
    return (m.get('content') or '').strip() if m else ''


def vul_aan(site, artikelen, maximum=PAGINA_MAX):
    """Haalt voor artikelen zonder intro de artikelpagina op. `artikelen` zijn dicts met ten minste
    url (en liefst titel en publisher_id). Geeft dezelfde dicts terug met intro en trefwoorden
    erbij, voor de pagina's die gelezen konden worden. Een pagina die er wel is maar geen
    beschrijving heeft komt terug met een lege intro: dan hoeft het niet nog eens geprobeerd.
    Stopt na twee mislukte aanvragen achter elkaar: dan wil de site dit kennelijk niet."""
    if site.get('pauze'):
        maximum = min(maximum, PAGINA_MAX_PAUZE)
    basis = urlparse(site['basis']).netloc.replace('www.', '')
    algemeen = algemene_beschrijving(site)
    uit, mislukt = [], 0
    for a in artikelen[:maximum]:
        url = a.get('url') or ''
        if urlparse(url).netloc.replace('www.', '') != basis:
            continue
        _wacht(site)
        try:
            r = requests.get(url, timeout=8, headers={'User-Agent': _AGENT})
        except requests.RequestException:
            mislukt += 1
            if mislukt >= 2:
                break
            continue
        if r.status_code in (404, 410):
            uit.append(dict(a, intro='', trefwoorden=[]))      # het artikel is weg: niet opnieuw proberen
            continue
        if not r.ok or not r.content[:400].lstrip().startswith(b'<'):
            mislukt += 1
            if mislukt >= 2:
                break
            continue
        mislukt = 0
        uit.append(dict(a, **lees_artikelpagina(r.content, a.get('titel', ''), algemeen)))
    return uit


def verzamel(site, haal_pagina=None):
    """Alle artikelen die nu op een eigen site te vinden zijn. `haal_pagina(url)` haalt een
    pagina op met de browser en geeft een BeautifulSoup terug; zonder die functie wordt alleen
    gebruikt wat al opgehaald was."""
    perid = {}
    bronnen = []

    bewaard = _paginas.get(site['site_id'])
    feed = uit_feed(site, pagina=bewaard)
    if feed:
        bronnen.append(f'feed {len(feed)}')
    for a in feed:
        perid[a['publisher_id']] = a

    is_voorpagina = bool(bewaard) and urlparse(bewaard[1]).path.strip('/') == ''
    paginas = [bewaard] if bewaard else []
    # De hele voorpagina gaat altijd mee. De meest-gelezen-lijst staat niet bij elke omroep op de
    # voorpagina, en de feed bevat maar een beperkt aantal artikelen.
    if haal_pagina and not is_voorpagina:
        try:
            _wacht(site)
            paginas.append((haal_pagina(site['basis']), site['basis']))
        except Exception as e:      # de browser kan van alles gooien; dit mag de ronde niet breken
            print(f"  Voorpagina van {site['naam']} ophalen lukte niet: {type(e).__name__}: {e}")
    # Pagina's die de site zelf opgeeft ("paginas" in regios.json) gaan altijd mee
    for adres in site.get('paginas', []) if haal_pagina else []:
        try:
            _wacht(site)
            paginas.append((haal_pagina(adres), adres))
        except Exception as e:
            print(f"  {adres} ophalen lukte niet: {type(e).__name__}: {e}")
    for soup, pagina_url in paginas:
        gevonden = uit_pagina(site, soup, pagina_url)
        bronnen.append(f'pagina {len(gevonden)}')
        for a in gevonden:
            if a['publisher_id'] in perid:
                continue            # de feed weet de publicatietijd, die gaat voor
            perid[a['publisher_id']] = a

    met_intro = sum(1 for a in perid.values() if a.get('intro'))
    print(f"  {site['naam']}: {len(perid)} eigen artikelen ({', '.join(bronnen) or 'niets gevonden'}"
          f"{f', {met_intro} met intro uit de feed' if feed else ''})")
    return list(perid.values())
