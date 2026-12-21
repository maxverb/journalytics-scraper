from urllib.parse import urlparse
from browser import haal_pagina_op
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd

SITE_ID    = 'eenvandaag_nl'
NAAM       = 'EenVandaag'
SCRAPE_URL = 'https://eenvandaag.avrotros.nl/'
TOP        = 5

def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = haal_pagina_op(SCRAPE_URL)

    # Staat twee keer in de HTML, pak alleen de eerste
    widget = soup.find('div', class_='most-read')
    if not widget:
        print("  ✗ Widget 'most-read' niet gevonden")
        return []

    items = widget.select('li.most-read-item')
    if not items:
        print("  ✗ Geen li items in widget")
        return []

    print(f"  ✓ {len(items)} items gevonden")

    artikelen = []
    geziene_ids = set()

    for positie, item in enumerate(items[:TOP], start=1):
        link = item.select_one('a')
        if not link:
            continue

        titel_el = link.select_one('h3.most-read-item-title')
        if not titel_el:
            continue
        ruwe_titel = titel_el.get_text(strip=True)

        url = link.get('href', '')
        if not url.startswith('http'):
            url = f"https://eenvandaag.avrotros.nl{url}"

        parsed = urlparse(url)
        delen  = [d for d in parsed.path.strip('/').split('/') if d]
        sectie = delen[0] if delen else ''
        # slug eindigt op -162946, dat is de publisher_id
        pub_id = delen[-1].rsplit('-', 1)[-1] if delen else ''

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
            'premium':         is_premium(ruwe_titel),
            'publicatie_tijd': haal_publicatie_tijd(ruwe_titel),
            'publisher_id':    pub_id,
            'sectie':          sectie,
        })

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
