"""Scraper voor WOS (wos.nl) - Omroep West.

Widget: dedicated pagina /meest-gelezen (Tailwind-frontend).
Structuur: div.grid > div > a[href] met h3 als titel.
Geen numeriek artikel-ID in URL → slug wordt als pub_id gebruikt.
"""
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

SITE_ID    = 'wos_nl'
NAAM       = 'WOS'
SCRAPE_URL = 'https://wos.nl/meest-gelezen'
BASIS_URL  = 'https://wos.nl'
TOP        = 10


def scrape():
    print(f"  Ophalen {NAAM} ({SCRAPE_URL})...")
    soup = haal_pagina_op(SCRAPE_URL, wait_selector='div.grid > div > a[href]')

    # ── Widget zoeken ────────────────────────────────────────────────
    # Pagina is gewijd aan meest-gelezen; zoek het grid-container div
    grid = soup.select_one('div.grid')
    if not grid:
        headings = [h.get_text(strip=True) for h in soup.find_all(['h1', 'h2', 'h3'])][:6]
        raise ValueError(
            f"[{NAAM}] 'div.grid' niet gevonden op {SCRAPE_URL}\n"
            f"  H1/H2/H3 headings op pagina: {headings or '(geen)'}\n"
            f"  → Controleer of de pagina bereikbaar is of de grid-klasse is gewijzigd."
        )

    # ── Items zoeken ─────────────────────────────────────────────────
    # Elke directe child-div van het grid bevat één artikel-link
    links = grid.select(':scope > div > a[href]')
    if not links:
        raise ValueError(
            f"[{NAAM}] Geen 'div > a[href]' gevonden in div.grid op {SCRAPE_URL}\n"
            f"  Grid-HTML (eerste 400 tekens): {str(grid)[:400]!r}\n"
            f"  → Controleer of de artikel-structuur is gewijzigd."
        )

    print(f"  ✓ {len(links)} items gevonden")

    # ── Artikelen verwerken ──────────────────────────────────────────
    artikelen   = []
    geziene_ids = set()

    for positie, link in enumerate(links[:TOP], start=1):
        href = link.get('href', '')
        artikel_url = href if href.startswith('http') else BASIS_URL + href

        titel_el = link.select_one('h3')
        if not titel_el:
            print(f"  ⚠ Item {positie}: geen h3-titel (url: {artikel_url}) — overgeslagen")
            continue

        ruwe_titel = titel_el.get_text(strip=True)
        if not ruwe_titel:
            print(f"  ⚠ Item {positie}: lege titel (url: {artikel_url}) — overgeslagen")
            continue

        # Geen numeriek ID → gebruik slug als pub_id
        slug = artikel_url.rstrip('/').rsplit('/', 1)[-1]
        pub_id = slug or None

        if pub_id and pub_id in geziene_ids:
            print(f"  ⚠ Item {positie}: duplicaat slug '{pub_id}' — overgeslagen")
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        artikelen.append({
            'positie':        positie,
            'titel':          verwerk_titel(ruwe_titel),
            'url':            artikel_url,
            'site_id':        SITE_ID,
            'uitgever':       SITE_ID,
            'collectie_id':   f'{SITE_ID}_meest_gelezen',
            'collectie_type': 'meest_gelezen',
            'scrape_url':     SCRAPE_URL,
            'premium':        False,
            'publisher_id':   pub_id,
            'sectie':         haal_sectie(artikel_url, SITE_ID),
        })

    if not artikelen:
        raise ValueError(
            f"[{NAAM}] 0 artikelen verwerkt uit {len(links)} links op {SCRAPE_URL}\n"
            f"  Zie de ⚠-waarschuwingen hierboven voor de oorzaak per item."
        )

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
