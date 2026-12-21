from browser import haal_pagina_op
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd, haal_publisher_id, haal_sectie

SITE_ID    = 'ad_nl'
NAAM       = 'AD'
SCRAPE_URL = 'https://www.ad.nl'
TOP        = 10

def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = haal_pagina_op(SCRAPE_URL)

    # Uit HTML dump: widget heeft exact aria-label="Meest gelezen"
    # Zoek alleen binnen die widget — nooit buiten
    widget = soup.find('div', attrs={'aria-label': 'Meest gelezen'})
    if not widget:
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
        pub_id  = haal_publisher_id(url, SITE_ID)
        sectie  = haal_sectie(url, SITE_ID)

        if pub_id and pub_id in geziene_ids:
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        artikelen.append({
            'positie':         positie,
            'titel':           verwerk_titel(ruwe_titel),
            'url':             url,
            'site_id':         SITE_ID,
            'uitgever':        SITE_ID,
            'collectie_id':    f'{SITE_ID}_meest_gelezen',
            'collectie_type':  'meest_gelezen',
            'scrape_url':      SCRAPE_URL,
            'premium':         premium,
            'publicatie_tijd': haal_publicatie_tijd(ruwe_titel),
            'publisher_id':    pub_id,
            'sectie':          sectie,
        })

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
