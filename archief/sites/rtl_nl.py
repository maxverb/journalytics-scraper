import re

from browser import haal_pagina_op

SITE_ID    = 'rtl_nl'
NAAM       = 'RTL.nl'
SCRAPE_URL = 'https://www.rtl.nl'
TOP        = 10


# ─── Cleaning (inline) ────────────────────────────────────────────────────────

def verwerk_titel(ruwe_titel: str) -> str:
    return ruwe_titel.strip()

def haal_publisher_id(url: str) -> str | None:
    # /nieuws/binnenland/artikel/5576038/titel → '5576038'
    match = re.search(r'/(\d{5,})/', url)
    return match.group(1) if match else None

def haal_sectie(url: str) -> str | None:
    # Pak alle pad-segmenten en geef het eerste terug dat niet 'artikel' is
    # /nieuws/binnenland/artikel/... → 'binnenland'
    # /boulevard/artikel/...        → 'boulevard'
    match = re.match(r'https?://(?:www\.)?rtl\.nl/(.+)', url)
    if not match:
        return None
    segmenten = [s for s in match.group(1).split('/') if s and s != 'artikel']
    # Als eerste segment een bekende rubriek is zonder subsectie (bv. 'boulevard'), gebruik dat
    # Anders gebruik het tweede segment (bv. 'binnenland' uit 'nieuws/binnenland')
    if len(segmenten) >= 2 and segmenten[0] != 'nieuws':
        return segmenten[0]
    return segmenten[1] if len(segmenten) >= 2 else segmenten[0] if segmenten else None


# ─── Scraper ──────────────────────────────────────────────────────────────────

def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = haal_pagina_op(SCRAPE_URL)

    # Zoek de 'Meest bekeken' heading
    heading = soup.find(
        lambda tag: tag.name in ('h2', 'h3', 'h4') and
        'meest bekeken' in tag.get_text(strip=True).lower()
    )

    if not heading:
        print("  ✗ 'Meest bekeken' sectie niet gevonden")
        return []

    # Zoek de dichtstbijzijnde container met artikellinks
    sectie_container = heading.find_parent(
        lambda tag: bool(tag.find('a', href=re.compile(r'/\d{5,}/')))
    )

    if not sectie_container:
        print("  ✗ Geen artikellijst gevonden onder 'Meest bekeken'")
        return []

    # Pak alle unieke artikellinks binnen deze sectie
    artikel_links = sectie_container.find_all('a', href=re.compile(r'/\d{5,}/'))

    gezien = set()
    uniek  = []
    for a in artikel_links:
        url = a['href']
        if not url.startswith('http'):
            url = f"https://www.rtl.nl{url}"
        if url not in gezien:
            gezien.add(url)
            uniek.append(a)

    if not uniek:
        print("  ✗ Geen artikellinks gevonden")
        return []

    print(f"  ✓ {len(uniek)} artikellinks gevonden in 'Meest bekeken'")

    artikelen   = []
    geziene_ids = set()

    for positie, a in enumerate(uniek[:TOP], start=1):
        url = a['href']
        if not url.startswith('http'):
            url = f"https://www.rtl.nl{url}"

        pub_id = haal_publisher_id(url)
        if pub_id and pub_id in geziene_ids:
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        # Titel: zoek heading element in de link, anders volledige tekst
        titel_el   = a.select_one('h2, h3, h4, h5, [class*="title"], [class*="heading"]')
        ruwe_titel = titel_el.get_text(strip=True) if titel_el else a.get_text(strip=True)

        if not ruwe_titel:
            continue

        artikelen.append({
            'positie':        positie,
            'titel':          verwerk_titel(ruwe_titel),
            'url':            url,
            'site_id':        SITE_ID,
            'uitgever':       SITE_ID,
            'collectie_id':   f'{SITE_ID}_meest_bekeken',
            'collectie_type': 'meest_gelezen',
            'scrape_url':     SCRAPE_URL,
            'premium':        False,
            'publisher_id':   pub_id,
            'sectie':         haal_sectie(url),
        })

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
