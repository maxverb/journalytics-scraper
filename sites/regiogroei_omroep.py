import re
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

TOP = 5

_ID_RE = re.compile(r'/(\d{5,})/[^/]+/?$')


def _haal_publisher_id(url: str) -> str | None:
    """Haalt het numerieke artikel-ID op uit een regiogroei-URL.

    Voorbeelden:
      /nieuws/2164548/vader-van-...     → '2164548'
      /economie/5077304/taxichauffeur-... → '5077304'
    """
    m = _ID_RE.search(url)
    return m.group(1) if m else None


def maak_scraper(site_id: str, naam: str, basis_url: str, scrape_url: str | None = None):
    """Geeft een scrape()-functie terug voor een regiogroei-omroep.

    Args:
        site_id:    unieke identifier, bv. 'rijnmond_nl'
        naam:       leesbare naam, bv. 'Rijnmond'
        basis_url:  domein incl. protocol, bv. 'https://www.rijnmond.nl'
        scrape_url: pagina om te scrapen; als None wordt basis_url gebruikt
    """
    url = scrape_url or basis_url

    def scrape():
        print(f"  Ophalen {naam} ({url})...")
        soup = haal_pagina_op(url)

        widget = soup.find('div', class_='groei-wa-list')
        if not widget:
            raise ValueError(
                f"'div.groei-wa-list' niet gevonden op {url}.\n"
                f"  Headings: {[h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])][:8]}"
            )

        items = widget.select('div.groei-list-item.news-list-item')
        if not items:
            raise ValueError(
                f"Geen div.groei-list-item op {url}.\n"
                f"  Widget-HTML: {str(widget)[:400]!r}"
            )

        print(f"  ✓ {len(items)} items gevonden")

        artikelen   = []
        geziene_ids = set()

        for positie, item in enumerate(items[:TOP], start=1):
            link = item.select_one('a.navigation-link')
            if not link:
                continue

            titel_el = item.select_one('h3.default')
            if not titel_el:
                continue
            ruwe_titel = titel_el.get_text(strip=True)
            if not ruwe_titel:
                continue

            href = link.get('href', '')
            if href.startswith('http'):
                artikel_url = href
            else:
                artikel_url = basis_url.rstrip('/') + '/' + href.lstrip('/')

            pub_id = _haal_publisher_id(artikel_url)
            if pub_id and pub_id in geziene_ids:
                continue
            if pub_id:
                geziene_ids.add(pub_id)

            artikelen.append({
                'positie':        positie,
                'titel':          verwerk_titel(ruwe_titel),
                'url':            artikel_url,
                'site_id':        site_id,
                'uitgever':       'regiogroei',
                'collectie_id':   f'{site_id}_meest_gelezen',
                'collectie_type': 'meest_gelezen',
                'scrape_url':     url,
                'premium':        False,
                'publisher_id':   pub_id,
                'sectie':         haal_sectie(artikel_url, site_id),
            })

        if not artikelen:
            raise ValueError(f"0 artikelen verwerkt uit {len(items)} items op {url}")

        print(f"  ✓ {len(artikelen)} artikelen verwerkt")
        return artikelen

    return scrape
