from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_publisher_id

TOP = 5


def _haal_sectie(url: str, stad_slug: str) -> str | None:
    """Geeft de sectie terug uit de URL, waarbij de stadsnaam wordt overgeslagen.

    https://indebuurt.nl/delft/eten-drinken/... → 'eten-drinken'
    https://indebuurt.nl/delft/artikel-titel~a1234/  → None
    """
    try:
        delen = [d for d in url.split('?')[0].split('/') if d]
        # delen: ['indebuurt.nl', 'delft', 'sectie', ...]
        if len(delen) >= 3 and delen[1] == stad_slug:
            sectie = delen[2]
            # Filter artikel-slugs (bevatten ~ of zijn erg lang zonder koppelstreep)
            if '~' not in sectie and len(sectie) < 50:
                return sectie
    except Exception:
        pass
    return None


# indebuurt heeft twee opmaken. De meeste steden hebben het blok dat ook het AD gebruikt. Utrecht
# heeft (december 2026) een nieuwere, waarin elk verhaal van de lijst een link is met
# data-list="meest gelezen", zijn plek in data-position en de kop in data-topic.
OUD = 'div[aria-label="Meest gelezen"] li.widget-list__item'
NIEUW = 'a[data-list="meest gelezen"]'
WACHT_OP = f'{OUD}, {NIEUW}'


def _oude_opmaak(soup):
    """(kop, adres, nummer) per verhaal, of None als het blok er niet is."""
    widget = soup.find('div', attrs={'aria-label': 'Meest gelezen'})
    if not widget:
        return None
    uit = []
    for item in widget.select('li.widget-list__item'):
        link = item.select_one('a.ankeiler__link')
        titel = item.select_one('div.ankeiler__title')
        if link and titel:
            uit.append((titel.get_text(strip=True), link.get('href', ''), link.get('data-content_id')))
    return uit


def _nieuwe_opmaak(soup):
    links = soup.select(NIEUW)
    if not links:
        return None

    def plek(link):
        try:
            return int(link.get('data-position', ''))
        except ValueError:
            return 999
    uit = []
    for link in sorted(links, key=plek):        # stabiel: zonder nummer de volgorde van de pagina
        kop = (link.get('data-topic') or '').strip()
        if not kop:
            el = link.select_one('p, h2, h3, h4')
            kop = el.get_text(' ', strip=True) if el else link.get_text(' ', strip=True)
        uit.append((kop, link.get('href', ''), link.get('data-content_id')))
    return uit


def maak_scraper(site_id: str, naam: str, stad_slug: str):
    """Geeft een scrape()-functie terug voor een InDeBuurt stad-pagina."""
    scrape_url = f'https://indebuurt.nl/{stad_slug}'

    def scrape():
        print(f"  Ophalen {naam} ({scrape_url})...")
        soup = haal_pagina_op(scrape_url, wait_selector=WACHT_OP, klaar_bij_selector=True)

        # De nieuwe opmaak staat in een blok met dezelfde naam als de oude, maar zonder de oude
        # regels erin. Een leeg oud blok is dus geen eindpunt: dan eerst de nieuwe opmaak proberen.
        items = _oude_opmaak(soup)
        if not items:
            nieuw = _nieuwe_opmaak(soup)
            if nieuw is not None:
                items = nieuw
        if items is None:
            raise ValueError(
                f"Widget 'Meest gelezen' niet gevonden op {scrape_url}.\n"
                f"  Headings: {[h.get_text(strip=True) for h in soup.find_all(['h2','h3'])][:8]}"
            )
        if not items:
            raise ValueError(f"Het blok 'Meest gelezen' op {scrape_url} heeft geen verhalen.")

        print(f"  ✓ {len(items)} items gevonden")

        artikelen   = []
        geziene_ids = set()

        for positie, (ruwe_titel, url, content_id) in enumerate(items[:TOP], start=1):
            if not ruwe_titel or not url:
                continue
            if not url.startswith('http'):
                url = f"https://indebuurt.nl{url}"

            pub_id = content_id or haal_publisher_id(url, site_id)
            if pub_id and pub_id in geziene_ids:
                continue
            if pub_id:
                geziene_ids.add(pub_id)

            artikelen.append({
                'positie':        positie,
                'titel':          verwerk_titel(ruwe_titel),
                'url':            url,
                'site_id':        site_id,
                'uitgever':       'indebuurt_nl',
                'collectie_id':   f'{site_id}_meest_gelezen',
                'collectie_type': 'meest_gelezen',
                'scrape_url':     scrape_url,
                'premium':        False,
                'publisher_id':   pub_id,
                'sectie':         _haal_sectie(url, stad_slug),
            })

        if not artikelen:
            raise ValueError(
                f"0 artikelen verwerkt uit {len(items)} items op {scrape_url}"
            )

        print(f"  ✓ {len(artikelen)} artikelen verwerkt")
        return artikelen

    return scrape
