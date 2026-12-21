import re

from browser import haal_pagina_op

SITE_ID    = 'nu_nl'
NAAM       = 'NU.nl'
SCRAPE_URL = 'https://www.nu.nl/meest-gelezen'
TOP        = 10


# ─── Cleaning (inline) ────────────────────────────────────────────────────────

def verwerk_titel(ruwe_titel: str) -> str:
    titel = ruwe_titel.strip()
    titel = re.sub(r'^NU\+\s*\|\s*', '', titel)                                      # strip 'NU+|' prefix
    titel = re.sub(r'\s*\d+\s*uur geleden in .+$', '', titel, flags=re.IGNORECASE)  # strip tijdssuffix
    return titel.strip()

def is_premium(ruwe_titel: str) -> bool:
    return bool(re.match(r'^NU\+', ruwe_titel.strip()))

def haal_publisher_id(url: str) -> str | None:
    match = re.search(r'/(\d{5,})/', url)
    return match.group(1) if match else None

def haal_sectie(url: str) -> str | None:
    match = re.match(r'https?://(?:www\.)?nu\.nl/([^/]+)/', url)
    return match.group(1) if match else None


# ─── Scraper ──────────────────────────────────────────────────────────────────

def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = haal_pagina_op(SCRAPE_URL)
    # NU.nl meest-gelezen pagina: pak alle links naar artikelen
    # NU.nl artikel-URLs bevatten altijd een numeriek ID, bv /tech/6234567/titel.html
    artikel_links = [
        a for a in soup.find_all('a', href=True)
        if re.search(r'/\d{5,}/', a['href'])
        and 'nu.nl' in a.get('href', '')
    ]
    # Dedup op URL
    gezien = set()
    uniek = []
    for a in artikel_links:
        url = a['href']
        if not url.startswith('http'):
            url = f"https://www.nu.nl{url}"
        if url not in gezien:
            gezien.add(url)
            uniek.append((url, a))
    if not uniek:
        print("  ✗ Geen artikellinks gevonden")
        return []
    print(f"  ✓ {len(uniek)} unieke artikellinks gevonden")
    artikelen = []
    geziene_ids = set()
    for positie, (url, a) in enumerate(uniek[:TOP], start=1):
        # Titel: tekst van de link zelf, of zoek heading erin
        titel_el = a.select_one('h2, h3, [class*="title"], [class*="heading"]')
        ruwe_titel = titel_el.get_text(strip=True) if titel_el else a.get_text(strip=True)
        if not ruwe_titel:
            continue
        pub_id = haal_publisher_id(url)
        if pub_id and pub_id in geziene_ids:
            continue
        if pub_id:
            geziene_ids.add(pub_id)
        artikelen.append({
            'positie':        positie,
            'titel':          verwerk_titel(ruwe_titel),
            'url':            url,
            'site_id':        SITE_ID,
            'uitgever':       SITE_ID,
            'collectie_id':   f'{SITE_ID}_meest_gelezen',
            'collectie_type': 'meest_gelezen',
            'scrape_url':     SCRAPE_URL,
            'premium':        is_premium(ruwe_titel),
            'publisher_id':   pub_id,
            'sectie':         haal_sectie(url),
        })
    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
