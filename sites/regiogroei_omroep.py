import re

import eigen
import licht
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

TOP = 10
ITEMS = 'div.groei-list-item.news-list-item'


def _widget(soup):
    """Het blok met de meest gelezen verhalen. Er staan meer van zulke blokken op de pagina:
    neem dat waarvan de kop met "Meest gelezen" begint (bij Rijnmond "Meest gelezen artikelen")."""
    blokken = soup.select('div.groei-wa-list')
    for blok in blokken:
        kop = blok.select_one('.modern-header-content')
        if kop and ' '.join(kop.get_text(' ', strip=True).split()).lower().startswith('meest gelezen'):
            return blok
    return None


def _haal(url):
    """De lijst staat in de HTML van de server, dus eerst zonder browser proberen."""
    try:
        soup = licht.haal(url)
        blok = _widget(soup)
        if blok is not None and blok.select(ITEMS):
            print('  ✓ Zonder browser opgehaald')
            return soup
        print('  Zonder browser geen lijst gevonden, nu met de browser')
    except licht.LichtFout as e:
        print(f'  Zonder browser lukte niet ({e}), nu met de browser')
    return haal_pagina_op(url, wait_selector='div.groei-wa-list div.groei-list-item')

_ID_RE = re.compile(r'/(\d{5,})/[^/]+/?$')


def _haal_publisher_id(url: str) -> str | None:
    """Haalt het numerieke artikel-ID op uit een regiogroei-URL.

    Voorbeelden:
      /nieuws/2164548/vader-van-...       → '2164548'
      /economie/5077304/taxichauffeur-... → '5077304'
    """
    m = _ID_RE.search(url)
    return m.group(1) if m else None


def maak_scraper(site_id: str, naam: str, basis_url: str, scrape_url: str | None = None,
                 uitgever: str = 'regiogroei', alleen_met_kop: bool = False):
    """Geeft een scrape()-functie terug voor een regiogroei-omroep.

    Args:
        site_id:    unieke identifier, bv. 'rijnmond_nl'
        naam:       leesbare naam, bv. 'Rijnmond'
        basis_url:  domein incl. protocol, bv. 'https://www.rijnmond.nl'
        scrape_url: pagina om te scrapen; als None wordt basis_url gebruikt
        uitgever:   waaronder een verhaal ontdubbeld wordt (uitgever plus artikelnummer). Elke
                    omroep nummert zijn eigen artikelen; met een eigen uitgever kan een nummer
                    van de ene omroep nooit samenvallen met dat van een andere.
        alleen_met_kop: alleen het blok met de kop "Meest gelezen" telt. Zonder dit valt de
                    scraper terug op het eerste blok van de pagina; op een pagina als /net-binnen
                    is dat de lijst met de nieuwste verhalen, en die is geen ranglijst.
    """
    url = scrape_url or basis_url

    def scrape():
        print(f"  Ophalen {naam} ({url})...")
        soup = _haal(url)
        # Dezelfde pagina levert ook de eigen artikelen voor "wat wij missen"
        eigen.onthoud_pagina(site_id, soup, url)

        # ── Widget zoeken ────────────────────────────────────────
        widget = _widget(soup)
        if widget is None and alleen_met_kop and soup.find('div', class_='groei-wa-list'):
            raise ValueError(
                f"[{naam}] Geen blok met de kop 'Meest gelezen' op {url}. De andere blokken op "
                "deze pagina zijn geen ranglijst en worden niet gelezen."
            )
        widget = widget or soup.find('div', class_='groei-wa-list')
        if not widget:
            groei_klassen = [
                ' '.join(el.get('class', []))
                for el in soup.find_all(class_=re.compile(r'groei'))
            ]
            headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])][:6]
            raise ValueError(
                f"[{naam}] 'div.groei-wa-list' niet gevonden op {url}\n"
                f"  Groei-elementen op pagina: {groei_klassen[:8] or '(geen)'}\n"
                f"  H2/H3 headings:            {headings or '(geen)'}\n"
                f"  → Mogelijk is de pagina offline, vereist login, of is de HTML-structuur gewijzigd."
            )

        widget_titel = widget.find(class_='modern-header-content')
        widget_naam  = widget_titel.get_text(strip=True) if widget_titel else '(onbekend)'

        # ── Items zoeken ─────────────────────────────────────────
        items = widget.select('div.groei-list-item.news-list-item')
        if not items:
            raise ValueError(
                f"[{naam}] Geen 'div.groei-list-item.news-list-item' in widget '{widget_naam}' op {url}\n"
                f"  Widget-HTML (eerste 500 tekens): {str(widget)[:500]!r}\n"
                f"  → Controleer of de widget-structuur is veranderd."
            )

        print(f"  ✓ Widget '{widget_naam}' — {len(items)} items gevonden")

        # ── Artikelen verwerken ──────────────────────────────────
        artikelen   = []
        geziene_ids = set()

        for positie, item in enumerate(items[:TOP], start=1):
            link = item.select_one('a.navigation-link')
            if not link:
                print(f"  ⚠ Item {positie}: geen 'a.navigation-link' — overgeslagen")
                continue

            # De kop staat meestal in h3.default; bij sommige omroepen in een andere kop of in de link zelf.
            titel_el = (item.select_one('h3.default') or item.select_one('h1, h2, h3, h4, h5')
                        or item.select_one('[class*="title"]') or link)

            ruwe_titel = titel_el.get_text(strip=True)
            if not ruwe_titel:
                print(f"  ⚠ Item {positie}: lege titel (link: {link.get('href', '?')}) — overgeslagen")
                continue

            href = link.get('href', '')
            if href.startswith('http'):
                artikel_url = href
            else:
                artikel_url = basis_url.rstrip('/') + '/' + href.lstrip('/')

            pub_id = _haal_publisher_id(artikel_url)
            if not pub_id:
                print(f"  ⚠ Item {positie}: geen numeriek ID in URL '{artikel_url}' — pub_id blijft None")
            if pub_id and pub_id in geziene_ids:
                print(f"  ⚠ Item {positie}: duplicaat pub_id '{pub_id}' — overgeslagen")
                continue
            if pub_id:
                geziene_ids.add(pub_id)

            artikelen.append({
                'positie':        positie,
                'titel':          verwerk_titel(ruwe_titel),
                'url':            artikel_url,
                'site_id':        site_id,
                'uitgever':       uitgever,
                'collectie_id':   f'{site_id}_meest_gelezen',
                'collectie_type': 'meest_gelezen',
                'scrape_url':     url,
                'premium':        False,
                'publisher_id':   pub_id,
                'sectie':         haal_sectie(artikel_url, site_id),
            })

        if not artikelen:
            raise ValueError(
                f"[{naam}] 0 artikelen verwerkt uit {len(items)} items op {url}\n"
                f"  Controleer de console-waarschuwingen hierboven voor de oorzaak per item."
            )

        print(f"  ✓ {len(artikelen)} artikelen verwerkt")
        return artikelen

    return scrape
