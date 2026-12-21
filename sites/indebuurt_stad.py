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


def maak_scraper(site_id: str, naam: str, stad_slug: str):
    """Geeft een scrape()-functie terug voor een InDeBuurt stad-pagina."""
    scrape_url = f'https://indebuurt.nl/{stad_slug}'

    def scrape():
        print(f"  Ophalen {naam} ({scrape_url})...")
        soup = haal_pagina_op(
            scrape_url,
            wait_selector='div[aria-label="Meest gelezen"] li.widget-list__item',
            klaar_bij_selector=True,
        )

        widget = soup.find('div', attrs={'aria-label': 'Meest gelezen'})
        if not widget:
            raise ValueError(
                f"Widget 'Meest gelezen' niet gevonden op {scrape_url}.\n"
                f"  Headings: {[h.get_text(strip=True) for h in soup.find_all(['h2','h3'])][:8]}"
            )

        items = widget.select('li.widget-list__item')
        if not items:
            raise ValueError(
                f"Geen li.widget-list__item in Meest gelezen widget op {scrape_url}.\n"
                f"  Widget-HTML: {str(widget)[:400]!r}"
            )

        print(f"  ✓ {len(items)} items gevonden")

        artikelen   = []
        geziene_ids = set()

        for positie, item in enumerate(items[:TOP], start=1):
            link = item.select_one('a.ankeiler__link')
            if not link:
                continue

            titel_el = item.select_one('div.ankeiler__title')
            if not titel_el:
                continue
            ruwe_titel = titel_el.get_text(strip=True)
            if not ruwe_titel:
                continue

            url = link.get('href', '')
            if not url.startswith('http'):
                url = f"https://indebuurt.nl{url}"

            pub_id = link.get('data-content_id') or haal_publisher_id(url, site_id)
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
