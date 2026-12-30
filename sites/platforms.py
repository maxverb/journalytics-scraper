"""Per platform: waar staat de meest-gelezen-lijst in de pagina?

Elke functie krijgt een BeautifulSoup en geeft per item (adres, kop) terug, None als het blok
niet op de pagina staat, of [] als het er staat maar leeg is. Zie sites/lijst.py.

De opbouw per platform komt uit het lijstonderzoek van 9 december 2026.
"""
import re
from datetime import datetime, timedelta, timezone

# Een artikeladres bij Pubble: ergens in het pad staat het artikelnummer
PUBBLE_ID = r'/(\d{4,})/[^/]*$'
_PUBBLE_ARTIKEL = re.compile(PUBBLE_ID)


def _tekst(el):
    return ' '.join(el.get_text(' ', strip=True).split()) if el else ''


def _kopje(soup, tags, begin='meest gelezen'):
    """Het eerste kopje waarvan de tekst met `begin` begint. De tekst mag over meerdere
    elementen verdeeld zijn ('Meest <span>gelezen</span>')."""
    for h in soup.find_all(tags):
        if _tekst(h).lower().startswith(begin):
            return h
    return None


# ── Pubble: Rodi, Het Kontakt en de titels met het onderdeel "MostRead" ──

def _pubble_kop(link):
    el = (link.select_one('[id="feed-title"]')       # Rodi
          or link.select_one('span.block')           # MostRead en Het Kontakt
          or link.find('span'))
    return _tekst(el)


def pubble(soup):
    blok = soup.select_one('div.component__most-read')
    if blok is None:
        kop = _kopje(soup, ['h3', 'h4'])             # Rodi (h3) en Het Kontakt (h4)
        blok = kop.parent if kop is not None else None
    if blok is None:
        return None
    return [(a['href'], _pubble_kop(a)) for a in blok.find_all('a', href=True)
            if _PUBBLE_ARTIKEL.search(a['href'].split('?')[0])]


def pubble_artikelen(soup, hoogstens=3):
    """De eerste artikelen op de startpagina, voor sites met de lijst alleen op artikelpagina's.
    Meer dan een, omdat een artikel voor abonnees alleen de inleiding toont en geen lijst."""
    uit = []
    for a in soup.find_all('a', href=True):
        href = a['href'].split('?')[0].split('#')[0]
        if (_PUBBLE_ARTIKEL.search(href) and not href.startswith(('mailto:', 'javascript:'))
                and href not in uit):
            uit.append(href)
            if len(uit) >= hoogstens:
                break
    return uit


def pubble_eerste_artikel(soup):
    """Het eerste artikel op de startpagina."""
    artikelen = pubble_artikelen(soup, hoogstens=1)
    return artikelen[0] if artikelen else None


def pubble_sectie(stukken):
    """De rubriek is het padstuk vlak voor het artikelnummer: /denhaag/112-nieuws/124307/kop"""
    for i, stuk in enumerate(stukken):
        if stuk.isdigit() and len(stuk) >= 4 and i > 0:
            return stukken[i - 1].lower()
    return None


# ── Digitaal Dagblad: Dagblad010, Dagblad070 en de plaatselijke dagbladen ──

def digitaal_dagblad(soup):
    for blok in soup.select('aside.zm-post-lay-e-area'):
        if _kopje(blok, ['h2', 'h3']) is None:
            continue
        uit = []
        for item in blok.select('article.zm-post-lay-a3'):
            link = item.select_one('h2.zm-post-title a[href]') or item.select_one('.zm-post-title a[href]')
            if link:
                uit.append((link['href'], _tekst(link)))
        return uit
    return None


def eerste_padstuk(stukken):
    """De rubriek is het eerste stuk van het pad: /Landelijk/kop, /Rotterdam & Regio/kop"""
    return stukken[0].lower() if len(stukken) > 1 else None


# ── Lokaal24: Schiedam24 en Vlaardingen24 ──

def lokaal24(soup):
    blok = soup.select_one('section.popular-news')
    if blok is None:
        return None
    uit = []
    for item in blok.select('li.popular-news-item'):
        if 'cloned' in (item.get('class') or []):        # de carrousel kan items dubbel zetten
            continue
        link = item.select_one('a[href]')
        kop = item.select_one('h3')
        if not link or not kop:
            continue
        # alleen de eigen tekst van de h3; er zit ook een pijltje in
        eigen = ' '.join(''.join(kop.find_all(string=True, recursive=False)).split())
        uit.append((link['href'], eigen or _tekst(kop)))
    return uit


# ── Losse sites ──

def den_haag_centraal(soup):
    kop = _kopje(soup, ['h2'])
    rij = kop.find_next('div', class_='articles-list__row') if kop is not None else None
    if rij is None:
        return None
    return [(a['href'], _tekst(a.select_one('.card__title')))
            for a in rij.select('a.card--article[href]')]


def omroep_delft(soup):
    blok = soup.select_one('div.sidebar-popular')        # kopje: "Nu populair"
    if blok is None:
        return None
    return [(a['href'], _tekst(a.select_one('.popular-item-title')))
            for a in blok.select('a.popular-item[href]')]


def omroep_archipel(soup):
    kop = soup.select_one('#home-meest-gelezen-heading') or _kopje(soup, ['h2'])
    lijst = kop.find_next('ol') if kop is not None else None
    if lijst is None:
        return None
    return [(a['href'], _tekst(a.find('span'))) for a in lijst.select('li a[href]')]


def rtv_dordrecht(soup):
    blok = soup.select_one('div.component-articles-popular-v2')
    if blok is None:
        return None
    return [(a['href'], _tekst(a.select_one('.title-value')) or a.get('title', ''))
            for a in blok.select('a.article-list-item[href]')]


def omroep_flevoland(soup):
    """Omroep Flevoland heeft een eigen platform: onder het kopje "Meest gelezen" op de voorpagina
    staat een lijst met kaarten; de kop van elk verhaal staat in een h5."""
    kop = _kopje(soup, ['h2', 'h3', 'h4'])
    if kop is None:
        return None
    lijst = kop.find_next_sibling(['ul', 'ol']) or kop.parent
    return [(a['href'], _tekst(a.find(['h3', 'h4', 'h5'])) or _tekst(a))
            for a in lijst.select('a[href^="/nieuws/"]')]


def een_zwolle(soup):
    """1Zwolle, de lokale omroep van Zwolle: het blok "Meest gelezen" op de voorpagina."""
    blok = soup.select_one('section.zw-most')
    if blok is None:
        return None
    return [(a['href'], _tekst(a.select_one('.zw-most__headline')) or _tekst(a))
            for a in blok.select('a.zw-most__link[href]')]


def twee(soup):
    """Twee, de lokale omroep van Vlaardingen en Schiedam (voorheen Schie): het blok "Meest
    bekeken" op de voorpagina. De link zelf is leeg en ligt over de kaart heen; de kop staat in de
    kaart, en anders in de titel van de link ('lees verder over ...')."""
    blok = soup.select_one('div.moduletable.populair')
    if blok is None:
        return None
    uit = []
    for a in blok.select('a.panellink[href]'):
        kop = _tekst(a.parent.find(['h3', 'h4', 'h5'])) if a.parent is not None else ''
        if not kop:
            kop = re.sub(r'^\s*lees verder over\s+', '', a.get('title', ''), flags=re.IGNORECASE)
        uit.append((a['href'], kop))
    return uit


WOS_ITEM = '[data-prepr-item-id] a[href^="/nieuws/artikel/"]'


def wos(soup):
    """De pagina /meest-gelezen. De lijst staat er twee keer in (telefoon en computer);
    sites/lijst.py ontdubbelt op adres en houdt de eerste volgorde aan."""
    if _kopje(soup, ['h1', 'h2']) is None:
        return None
    # Zonder items is de pagina niet goed geladen: deze pagina heeft altijd een lijst.
    return [(a['href'], _tekst(a.find('h3'))) for a in soup.select(WOS_ITEM)] or None


# ── Omroep Brabant (eigen site) ──

def omroep_brabant(soup):
    """De pagina /mostviewed van Omroep Brabant: een ranglijst zonder kopje. De klassenamen hebben
    een wisselend achtervoegsel (article-teaser_title__a1b2c), dus het begin van de naam telt."""
    uit = []
    for kop in (soup.find('main') or soup).select('h3[class*="article-teaser_title"]'):
        link = kop.find_parent('a', href=True) or kop.find('a', href=True)
        if link is None:
            kaart = kop.find_parent('article')
            link = kaart.select_one('a[href^="/nieuws/"]') if kaart is not None else None
        if link is not None and '/nieuws/' in link['href']:
            uit.append((link['href'], _tekst(kop)))
    return uit or None          # deze pagina heeft altijd een lijst


# ── Nieuws.nl: een site per plaats ──

def nieuws_nl(soup):
    """De lijst "Meest Gelezen" in de zijbalk van een artikelpagina."""
    for blok in soup.select('section[class*="articlesList--ClassicVertical"]'):
        if _kopje(blok, ['h2', 'h3']) is not None:
            return [(a['href'], _tekst(a.find('h4'))) for a in blok.find_all('a', href=True) if a.find('h4')]
    return None


_NIEUWSNL_ARTIKEL = re.compile(r'^https?://[a-z-]+\.nieuws\.nl/[a-z0-9-]+/[a-z0-9]+(?:-[a-z0-9]+){2,}/?$')


def nieuws_nl_artikelen(soup):
    """Artikelen van de voorpagina om de lijst op te lezen: https://dongen.nieuws.nl/gemeente/kop-van-het-artikel

    Eerst het onderste artikel. Een artikel dat zelf in de lijst staat, laat zichzelf daar weg
    (gemeten op 26 december 2026), en onderaan staat meestal een ouder verhaal. Daarna de twee
    bovenste, meestal de nieuwste: daaraan is te zien of de site stil ligt (nieuws_nl_te_oud)."""
    uit = []
    for a in soup.find_all('a', href=True):
        href = a['href'].split('?')[0].split('#')[0]
        if _NIEUWSNL_ARTIKEL.match(href) and not href.startswith('https://www.') \
                and '/adverteren/' not in href and href not in uit:
            uit.append(href)
    return uit[-1:] + uit[:-1][:2]


# In "Meest Gelezen" staan alleen verhalen van de laatste twee dagen. Is er niets van die leeftijd,
# dan laat de site het hele blok weg (gemeten op 26 december 2026 bij zeven edities).
_NIEUWSNL_UREN = 48
_NIEUWSNL_DATUM = re.compile(r'"datePublished\\?"\s*:\s*\\?"([0-9T:.+Z -]{16,35})')


def nieuws_nl_te_oud(soup):
    """Is dit artikel te oud voor de lijst? Zonder leesbare datum: nee."""
    meta = soup.select_one('meta[property="article:published_time"][content]')
    m = None if meta else _NIEUWSNL_DATUM.search(str(soup))
    if not meta and not m:
        return False
    try:
        tijd = datetime.fromisoformat((meta['content'] if meta else m.group(1)).strip().replace('Z', '+00:00'))
    except ValueError:
        return False
    if tijd.tzinfo is None:
        tijd = tijd.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - tijd > timedelta(hours=_NIEUWSNL_UREN)


# ── Losse sites in Brabant en Fryslân ──

def tilburgers(soup):
    """Tilburgers.nl: het blok "Veel gelezen" van een WordPress-plugin (Top 10)."""
    blok = soup.select_one('section[id^="widget_tptn_pop"]')
    if blok is None:
        return None
    uit = []
    for li in blok.select('li'):
        links = li.select('a.tptn_link') or li.select('a[href]')
        # Een item kan twee links hebben: het plaatje (zonder tekst) en de kop
        link = next((a for a in links if _tekst(a)), None)
        if link is not None:
            uit.append((link['href'], _tekst(link.select_one('.tptn_title')) or _tekst(link)))
    return uit


def rtv_nof(soup):
    """RTV NOF: de verhalen in de lijst hebben geen link. Het laatste stuk van het adres staat in
    data-name; het weerbericht staat er altijd tussen en is geen verhaal."""
    blok = soup.select_one('#sidebar-container-popular-news')
    if blok is None:
        return None
    uit = []
    for item in blok.select('article'):
        houder = item if item.get('data-name') else item.select_one('[data-name]')
        naam = (houder.get('data-name') or '').strip('/ ') if houder is not None else ''
        if naam and not naam.startswith('weerbericht'):
            uit.append((f'/{naam}/', _tekst(item.find(['h2', 'h3']))))
    return uit


def fryn(soup):
    """FRYN: "Meest gelezen deze maand"."""
    blok = soup.select_one('div.most-read')
    if blok is None:
        return None
    return [(a['href'], _tekst(a)) for a in blok.select('a[href]') if re.search(r'/20\d\d/\d\d/', a['href'])]


def waldnet(soup):
    for blok in soup.select('div.widget'):
        kop = blok.select_one('div.widget-header')
        if kop is not None and _tekst(kop).lower().startswith('meest gelezen'):
            return [(a['href'], _tekst(a)) for a in blok.select('ul.news-list > li > a[href]')]
    return None


# ── NH en AT5 (eigen sites) ──

def nh_media(soup):
    """NH en AT5 hebben hetzelfde platform. De klassenamen hebben een wisselend achtervoegsel."""
    blok = soup.select_one('section[class*="most-read-articles_container"]')
    if blok is None:
        kop = _kopje(soup, ['h2'])
        blok = kop.find_parent('section') if kop is not None else None
    if blok is None:
        return None
    return [(a['href'], _tekst(a.find(class_=re.compile('most-read_title')) or a.find(['h2', 'h3'])) or _tekst(a))
            for a in blok.select('li a[href]')]


# ── Het Parool ──

PAROOL_ITEM = '[data-list-name^="Best gelezen"][data-type="article"]'


def parool(soup):
    """Het blok "Best gelezen". Elk verhaal heeft zijn plek in data-position. De lijst kan er voor
    telefoon en computer twee keer in staan; sites/lijst.py ontdubbelt op artikelnummer."""
    items = soup.select(PAROOL_ITEM)
    if not items:
        return None
    def plek(el):
        waarde = str(el.get('data-position') or '')
        return int(waarde) if waarde.isdigit() else 999
    uit = []
    for el in sorted(items, key=plek):
        link = el if el.name == 'a' and el.get('href') else el.find('a', href=True) or el.find_parent('a', href=True)
        if link is not None:
            kop = el.select_one('[data-teaser-title]') or el.find(['h1', 'h2', 'h3', 'h4']) or link
            uit.append((link['href'], _tekst(kop)))
    return uit


# ── Losse sites in Noord-Holland ──

def de_orkaan(soup):
    kop = _kopje(soup, ['h1', 'h2', 'h3'])
    lijst = kop.find_next('ul', class_='post-number') if kop is not None else None
    if lijst is None:
        return None
    return [(a['href'], _tekst(a.select_one('span.flex-1')) or _tekst(a)) for a in lijst.select('li > a[href]')]


def west_friesland(soup):
    """Streekomroep West-Friesland. Het blok staat er twee keer in, voor telefoon en computer, zonder
    vaste klasse: de kleinste omhullende van het kopje met minstens twee verhalen is het blok."""
    for kop in soup.find_all(['h2', 'h3'], class_='brxe-heading'):
        if not _tekst(kop).lower().startswith('meest gelezen'):
            continue
        for ouder in list(kop.parents)[:5]:
            links = [(a['href'], _tekst(a)) for a in ouder.select('a[href]')
                     if _tekst(a) and not re.search(r'/(categorie|author|tag)/|^#', a['href'])]
            if len({href for href, _ in links}) >= 2:
                return links
    return None


def nivo(soup):
    kop = _kopje(soup, ['h2', 'h3', 'h4'])
    if kop is None:
        return None
    # Het dichtstbijzijnde vak om het kopje heen waar verhalen in staan
    blok = next((v for v in kop.parents if v.select_one('div.listing-item')), None)
    if blok is None:
        return None
    uit = []
    for item in blok.select('div.listing-item'):
        a = item.select_one('a.title[href]') or next((x for x in item.select('a[href]') if _tekst(x)), None)
        if a is not None:
            uit.append((a['href'], _tekst(a)))
    return uit


# ── Losse sites, gevonden in de zoekronde van 25 december 2026 ──

def omroep_zout(soup):
    """Omroep ZOUT: het blok "Meest gelezen" op de voorpagina."""
    lijst = soup.select_one('ul.ozm-mv__list')
    if lijst is None:
        return None
    uit = []
    for a in lijst.select('.ozm-mv__item-title a[href]'):
        for label in a.select('.ozm-title-badge'):      # "Video" achter de kop
            label.extract()
        uit.append((a['href'], _tekst(a)))
    return uit


def hollands_midden_112(soup):
    """112HM: "Meest gelezen berichten" uit het WordPress-thema HitMag."""
    blok = soup.select_one('div.hitmag-popular-posts')
    if blok is None:
        return None
    return [(a['href'], _tekst(a)) for a in blok.select('.hms-title a[href]')]


def hv_zeeland(soup):
    """HVZeeland: de pagina Best bekeken heeft een top 10 per periode; wij nemen de laatste zeven
    dagen. De site zet het nummer voor de kop en de datum erachter."""
    kop = _kopje(soup, ['h2'], 'top 10 laatste 7 dagen')
    lijst = kop.find_next_sibling('div') if kop is not None else None
    if lijst is None or 'best-viewed' not in (lijst.get('class') or []):
        return None
    return [(a['href'], re.sub(r'^\d+\.\s*|\s*\(\d\d-\d\d-\d{4}\)$', '', _tekst(a)))
            for a in lijst.select('li a[href*="/nieuws/"]')]


def gic(soup):
    """Groninger Internet Courant: "Best gelezen" op de voorpagina."""
    kop = _kopje(soup, ['h2'], 'best gelezen')
    blok = kop.parent if kop is not None else None
    if blok is None:
        return None
    return [(a['href'], _tekst(a.find('h2'))) for a in blok.select('a[href]') if a.find('h2') is not None]


def prepr_blok(soup):
    """RTV Stichtse Vecht en 1Zuid: het blok "Meest gelezen" naast het nieuws. De opbouw lijkt op die
    van de WOS, maar deze twee hebben geen pagina /meest-gelezen."""
    blok = soup.find(attrs={'wire:key': 'most-read-overview-component'})
    if blok is None:
        return None
    return [(a['href'], _tekst(a)) for a in blok.select('a[data-prepr-item-id][href]')]


def drents_nieuws(soup):
    """Drents Nieuws en Assen Stad: "Meest gelezen" in de zijbalk. De site kapt lange koppen af."""
    blok = soup.select_one('div.sidebar-box.mostRead')
    if blok is None:
        return None
    return [(a['href'], _tekst(a)) for a in blok.select('a[itemprop="name"][href]')]


def menterwolde(soup):
    """Menterwolde.info: "Meest gelezen" rechts op de pagina."""
    blok = soup.select_one('div.mostviews')
    if blok is None:
        return None
    uit = []
    for a in blok.select('.blogjecontent a[href]'):
        kop = _tekst(a)
        try:                                            # de site codeert letters als ë en ü dubbel
            kop = kop.encode('cp1252').decode('utf-8')
        except UnicodeError:
            pass
        uit.append((a['href'], kop))
    return uit


def oog(soup):
    """OOG Groningen: "Populaire berichten" naast een artikel."""
    items = soup.select('li.popular-post a.small-post-link[href]')
    return [(a['href'], _tekst(a.select_one('.small-post-link__title'))) for a in items] or None


def oog_artikelen(soup, hoogstens=3):
    """De eerste artikelen op de voorpagina: https://www.oogtv.nl/2026/12/kop-van-het-artikel/"""
    adressen = [a['href'] for a in soup.find_all('a', href=re.compile(r'oogtv\.nl/20\d\d/\d\d/[^/]+/?$'))]
    return list(dict.fromkeys(adressen))[:hoogstens]


def vrmg(soup):
    """VRMG: "Best gelezen" in de zijbalk; voor de kop staat het nummer."""
    for blok in soup.select('div.sidebar-content-block'):
        if _kopje(blok, ['div', 'h2', 'h3', 'h4', 'span'], 'best gelezen') is not None:
            return [(a['href'], re.sub(r'^\d+\s+', '', _tekst(a))) for a in blok.select('a[href]')]
    return None


def lelystad_112(soup):
    """112Lelystad: "Meest gelezen" onder aan de voorpagina."""
    lijst = soup.select_one('ol.wp112-most-read__list')
    if lijst is None:
        return None
    return [(a['href'], _tekst(a.select_one('.wp112-most-read__title')))
            for a in lijst.select('a.wp112-most-read__link[href]')]


def noorder_nieuws(soup):
    """NoorderNieuws: "Meest gelezen" naast een artikel."""
    lijst = soup.select_one('ol.sidebar-list--ranked')
    if lijst is None:
        return None
    return [(a['href'], _tekst(a.select_one('.sidebar-list__title')))
            for a in lijst.select('a.sidebar-list__link--ranked[href]')]


def noorder_nieuws_artikelen(soup, hoogstens=3):
    """De eerste artikelen op de voorpagina: https://noordernieuws.nl/2026/12/video/kop-van-het-artikel/"""
    adressen = [a['href'] for a in
                soup.find_all('a', href=re.compile(r'noordernieuws\.nl/20\d\d/\d\d/[^/]+/[^/]+/?$'))]
    return list(dict.fromkeys(adressen))[:hoogstens]


# ── Losse sites, gevonden in de zoekronde van 26 december 2026 ──

def twente_112(soup):
    """112Twente: "Meest gelezen" in de zijbalk van de voorpagina."""
    for blok in soup.select('div.naf-sidebar-list'):
        if _tekst(blok.select_one('.naf-sidebar-list-title')).lower().startswith('meest gelezen'):
            return [(a['href'], _tekst(a.select_one('.naf-sidebar-list-text')))
                    for a in blok.select('a.naf-sidebar-list-item[href]')]
    return None


def stedendriehoek(soup):
    """Stedendriehoek (Apeldoorn, Deventer, Zutphen): drie kaarten in de rij onder het kopje. De link
    ligt leeg over de kaart heen en boven de kop staat de rubriek, ook in een h2."""
    kop = _kopje(soup, ['h2'])
    rij = kop.parent.find_next_sibling('div') if kop is not None else None
    if rij is None:
        return None
    uit = []
    for kaart in rij.select('div.partial-post'):
        link = kaart.select_one('a.clickable[href]')
        titel = kaart.select_one('h2:not(.primary-category)')
        if link is not None and titel is not None:
            uit.append((link['href'], _tekst(titel)))
    return uit


def oldambt_nu(soup):
    """OldambtNu: "Afgelopen week meest gelezen", geteld over zeven dagen."""
    for blok in soup.select('div.widget.posts-list'):
        if _tekst(blok.select_one('.widget-title')).lower().startswith('afgelopen week meest gelezen'):
            return [(a['href'], _tekst(a)) for a in blok.select('a.post-title[href]')]
    return None


def streek44(soup):
    """Streek44, de streekomroep van Amstelland en de Meerlanden."""
    for blok in soup.select('div.blogsy-post-nexo-widget'):
        if _tekst(blok.select_one('.blogsy-section-heading')).lower().startswith('meest gelezen'):
            return [(a['href'], _tekst(a)) for a in blok.select('article h4.title a[href]')]
    return None


def glimlach_twente(soup):
    """Glimlach Twente en Lokaal Twente: het blok "Meest gelezen" met drie verhalen."""
    kop = _kopje(soup, ['h2'])
    if kop is None:
        return None
    return [(a['href'], _tekst(a.select_one('.title')))
            for a in kop.parent.select('a.article-thumbnail-list-item[href]')]


# De plaatselijke dagbladen van XYTO (Amsterdams Dagblad, Haags Dagblad en zo'n negentig andere) delen
# deze rubrieken: dezelfde landelijke en betaalde stukken op elke site. Ze tellen hier niet mee.
XYTO_GEDEELD = {'feestdagen', 'goededoelen', 'specials', 'zorg-en-gezondheid'}


def xyto_dagblad(soup):
    blok = soup.select_one('div.card.topviewed')
    if blok is None:
        return None
    uit = []
    for a in blok.select('a[href]'):
        # De adressen zijn relatief aan de voorpagina: gemeente/kop-van-het-artikel
        pad = re.sub(r'^https?://[^/]+', '', a['href']).lstrip('/')
        if _tekst(a) and '/' in pad and pad.split('/')[0] not in XYTO_GEDEELD:
            uit.append(('/' + pad, _tekst(a)))
    return uit


# ── Losse sites, gevonden in de zoekronde van 29 december 2026 ──

def nederland_112_artikelen(soup, hoogstens=3):
    """De eerste artikelen op de voorpagina van GelreNieuws, 112Brabant, 112Utrecht en 112 Overijssel.
    Het adres begint met jaar en maand, soms met de dag en 'video' erbij: /2026/12/29/video/kop-van-het-artikel/"""
    adressen = [a['href'] for a in
                soup.find_all('a', href=re.compile(r'/20\d\d/\d\d/(?:\d\d/)?(?:video/)?[^/?#]*-[^/?#]*/?$'))]
    return list(dict.fromkeys(adressen))[:hoogstens]


def flashphoto(soup):
    """Flashphoto: "Meest gelezen in de laatste 7 dagen". Het blok "Lokaal nieuws" ernaast heeft dezelfde
    opmaak, dus het kopje telt. Voor de kop staat het nummer."""
    for blok in soup.select('div.fp-side-widget'):
        if _tekst(blok.select_one('.fp-side-widget-header')).lower().startswith('meest gelezen'):
            return [(a['href'], re.sub(r'^\d+\.\s*', '', _tekst(a.select_one('.fp-more-city-news-title'))))
                    for a in blok.select('a.fp-more-city-news-item[href]')]
    return None


A1_ITEM = '[data-widget-type="most_read"] a.nn2-widget-list-item[href]'


def a1_mediagroep(soup):
    """A1 Mediagroep (Barneveld, Nijkerk): "Meest gelezen" in de zijbalk, met drie verhalen van de
    laatste zeven dagen. De site zet het blok er pas met JavaScript neer."""
    for blok in soup.select('div.sidebar-content-block'):
        if _kopje(blok, ['h3']) is not None:
            return [(a['href'], _tekst(a.strong)) for a in blok.select('a.nn2-widget-list-item[href]')]
    return None


# ── Losse sites, gevonden in de zoekronde van 30 december 2026 ──

def regio_voorne_aan_zee(soup):
    """RegioVoorneaanZee: "Meest gelezen" in de zijbalk van de voorpagina."""
    lijst = soup.select_one('ol.rk-sidebar-popular')
    if lijst is None:
        return None
    return [(a['href'], _tekst(a)) for a in lijst.select('a[href]')]
