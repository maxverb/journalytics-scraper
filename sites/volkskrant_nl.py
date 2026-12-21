import re
from browser import haal_pagina_op

SITE_ID    = 'volkskrant_nl'
NAAM       = 'de Volkskrant'
SCRAPE_URL = 'https://www.volkskrant.nl/best-gelezen'
TOP        = 10

def verwerk_titel(ruwe_titel: str) -> str:
    return ruwe_titel.strip()

def is_premium(article_el) -> bool:
    return bool(article_el.select_one('[class*="pluslabel-vk"]'))

def haal_publisher_id(url: str) -> str | None:
    match = re.search(r'~([^/]+?)(?:/|$)', url)
    return match.group(1) if match else None

def haal_sectie(url: str) -> str | None:
    match = re.match(r'https?://(?:www\.)?volkskrant\.nl/([^/~]+)', url)
    sectie = match.group(1) if match else None
    return sectie if sectie and sectie not in ('best-gelezen',) else None

def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = haal_pagina_op(SCRAPE_URL)

    artikel_links = [
        a for a in soup.find_all('a', href=True)
        if re.search(r'~[a-z0-9]+', a['href'])
        and 'volkskrant.nl' in a.get('href', '')
    ]

    gezien = set()
    uniek  = []
    for a in artikel_links:
        url = a['href']
        if not url.startswith('http'):
            url = f"https://www.volkskrant.nl{url}"
        if url not in gezien:
            gezien.add(url)
            uniek.append((url, a))

    if not uniek:
        print("  ✗ Geen artikellinks gevonden")
        return []

    print(f"  ✓ {len(uniek)} unieke artikellinks gevonden")

    artikelen   = []
    geziene_ids = set()

    for positie, (url, a) in enumerate(uniek[:TOP], start=1):
        pub_id = haal_publisher_id(url)
        if pub_id and pub_id in geziene_ids:
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        titel_el = a.select_one('[data-teaser-title]')
        ruwe_titel = titel_el.get_text(strip=True) if titel_el else a.get_text(strip=True)

        if not ruwe_titel:
            continue

        container = a.find_parent('article') or a.find_parent('li') or a

        artikelen.append({
            'positie':        positie,
            'titel':          verwerk_titel(ruwe_titel),
            'url':            url,
            'site_id':        SITE_ID,
            'uitgever':       SITE_ID,
            'collectie_id':   f'{SITE_ID}_meest_gelezen',
            'collectie_type': 'meest_gelezen',
            'scrape_url':     SCRAPE_URL,
            'premium':        is_premium(container),
            'publisher_id':   pub_id,
            'sectie':         haal_sectie(url),
        })

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
