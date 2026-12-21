import licht
from browser import haal_pagina_op
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd, haal_publisher_id, haal_sectie
from sites.lijst import GeenLijst

# De lijst zelf, of het blok "Net binnen" dat op elke gemeentepagina staat. Zodra een van de
# twee er is weten we waar we aan toe zijn; zo wacht een pagina zonder lijst niet tien seconden.
WACHT_OP = 'div[aria-label="Meest gelezen"] li.widget-list__item, [aria-label="Net binnen"]'

TOP = 10


def _is_ad_pagina(soup):
    """Een echte gemeentepagina, en niet de toestemmingspagina van DPG."""
    return bool(soup.find(attrs={'aria-label': 'Meest gelezen'})
                or soup.find(attrs={'aria-label': 'Net binnen'})
                or len(soup.select('.ankeiler')) >= 10)

def maak_scraper(site_id, naam, scrape_url):
    """Geeft een scrape()-functie terug voor een AD gemeente-pagina."""

    def scrape():
        print(f"  Ophalen {naam} ({scrape_url})...")
        # Het blok staat in de HTML van de server. Krijgen we die zonder browser (dus geen
        # toestemmingspagina) en staat de lijst erin, dan is de browser niet nodig. Ontbreekt
        # de lijst, dan oordeelt de browser: alleen die uitkomst telt als "geen lijst".
        soup = licht.probeer(scrape_url, _is_ad_pagina)
        if soup is not None and soup.select('div[aria-label="Meest gelezen"] li.widget-list__item'):
            print('  ✓ Zonder browser opgehaald')
        else:
            soup = haal_pagina_op(scrape_url, wait_selector=WACHT_OP, klaar_bij_selector=True)

        widget = soup.find('div', attrs={'aria-label': 'Meest gelezen'})
        if not widget:
            # Bij kleine gemeenten heeft het AD soms geen blok "Meest gelezen". Staat de rest
            # van de gemeentepagina er wel, dan is dat geen storing.
            if _is_ad_pagina(soup):
                raise GeenLijst('de gemeentepagina heeft geen blok "Meest gelezen"')
            print("  ✗ Widget 'Meest gelezen' niet gevonden")
            return []

        items = widget.select('li.widget-list__item')
        if not items:
            print("  ✗ Geen li items in widget")
            return []

        print(f"  ✓ {len(items)} items in Meest gelezen widget")

        artikelen = []
        geziene_ids = set()

        for positie, item in enumerate(items[:TOP], start=1):
            titel_el = item.select_one('div.ankeiler__title')
            if not titel_el:
                continue
            ruwe_titel = titel_el.get_text(strip=True)

            link = item.select_one('a.ankeiler__link')
            if not link:
                continue
            url = link.get('href', '')
            if not url.startswith('http'):
                url = f"https://www.ad.nl{url}"

            premium = bool(item.select_one('.premium__text')) or is_premium(ruwe_titel)
            pub_id  = haal_publisher_id(url, site_id)
            sectie  = haal_sectie(url, site_id)

            if pub_id and pub_id in geziene_ids:
                continue
            if pub_id:
                geziene_ids.add(pub_id)

            artikelen.append({
                'positie':         positie,
                'titel':           verwerk_titel(ruwe_titel),
                'url':             url,
                'site_id':         site_id,
                'uitgever':        'ad_nl',
                'collectie_id':    f'{site_id}_meest_gelezen',
                'collectie_type':  'meest_gelezen',
                'scrape_url':      scrape_url,
                'premium':         premium,
                'publicatie_tijd': haal_publicatie_tijd(ruwe_titel),
                'publisher_id':    pub_id,
                'sectie':          sectie,
            })

        print(f"  ✓ {len(artikelen)} artikelen verwerkt")
        return artikelen

    return scrape
