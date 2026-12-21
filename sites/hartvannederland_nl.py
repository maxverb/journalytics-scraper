from urllib.parse import urlparse
from browser import haal_pagina_op
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd

SITE_ID    = 'hartvannederland_nl'
NAAM       = 'Hart van Nederland'
SCRAPE_URL = 'https://www.hartvannederland.nl/politiek/beleid/artikelen/overijssel-hardenberg-coa-houdt-opvang-toch-open'
TOP        = 5

def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = haal_pagina_op(SCRAPE_URL)

    items = soup.select('h6.mui-15yh185')
    if not items:
        print("  ✗ Geen h6 items gevonden")
        return []

    print(f"  ✓ {len(items)} items gevonden")

    artikelen = []
    geziene_slugs = set()

    for positie, titel_el in enumerate(items[:TOP], start=1):
        ruwe_titel = titel_el.get_text(strip=True)
        if not ruwe_titel:
            continue

        link = titel_el.find_parent('a')
        url = ''
        if link:
            url = link.get('href', '')
            if not url.startswith('http'):
                url = f"https://www.hartvannederland.nl{url}"

        parsed = urlparse(url)
        delen  = [d for d in parsed.path.strip('/').split('/') if d]
        sectie = delen[0] if delen else ''
        slug   = delen[-1] if delen else ruwe_titel

        if slug in geziene_slugs:
            continue
        geziene_slugs.add(slug)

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
            'publisher_id':    None,
            'sectie':          sectie,
        })

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
