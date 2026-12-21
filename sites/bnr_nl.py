from urllib.parse import urlparse, urlunparse, parse_qs, urlencode
from browser import haal_pagina_op
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd

SITE_ID    = 'bnr_nl'
NAAM       = 'BNR'
SCRAPE_URL = 'https://www.bnr.nl/nieuws'
TOP        = 5

def strip_tracking(url):
    parsed = urlparse(url)
    params = {k: v for k, v in parse_qs(parsed.query).items() if not k.startswith('itm_')}
    schoon = parsed._replace(query=urlencode(params, doseq=True))
    return urlunparse(schoon)

def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = haal_pagina_op(SCRAPE_URL)

    widget = soup.find('section', class_=lambda c: c and any('top-read' in cls for cls in c))
    if not widget:
        print("  ✗ Sectie 'top-read' niet gevonden")
        return []

    items = widget.select('ul li')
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

        titel_el = link.select_one('h3')
        if not titel_el:
            continue
        ruwe_titel = titel_el.get_text(strip=True)

        url = strip_tracking(link.get('href', ''))
        if not url.startswith('http'):
            url = f"https://www.bnr.nl{url}"

        pub_id = link.get('data-article-id', '')

        parsed = urlparse(url)
        delen  = [d for d in parsed.path.strip('/').split('/') if d]
        # pad: nieuws/economie/10595753/slug → index 1 is sectie
        sectie = delen[1] if len(delen) > 1 else delen[0] if delen else ''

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
