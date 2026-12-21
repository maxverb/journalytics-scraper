"""Scraper voor MAX Vandaag (maxvandaag.nl) — Omroep MAX.

Widget: 'TOP 5 meest gelezen' binnen section#populair.
Structuur: WordPress-frontend met stabiele semantische klassen.
Geen numeriek artikel-ID in URL → URL-slug wordt als pub_id gebruikt.
"""
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

SITE_ID    = 'maxvandaag_nl'
NAAM       = 'MAX Vandaag'
SCRAPE_URL = 'https://www.maxvandaag.nl'
TOP        = 5


def scrape():
    print(f"  Ophalen {NAAM} ({SCRAPE_URL})...")
    soup = haal_pagina_op(SCRAPE_URL)

    # ── Widget zoeken ────────────────────────────────────────────────
    # section#populair > div.most-read > ul.most-read-content-cover
    sectie_el = soup.select_one('section#populair')
    if not sectie_el:
        headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])][:6]
        raise ValueError(
            f"[{NAAM}] 'section#populair' niet gevonden op {SCRAPE_URL}\n"
            f"  H2/H3 headings op pagina: {headings or '(geen)'}\n"
            f"  → Controleer of de sectie aanwezig is of het id is gewijzigd."
        )

    lijst = sectie_el.select_one('ul.most-read-content-cover')
    if not lijst:
        raise ValueError(
            f"[{NAAM}] 'ul.most-read-content-cover' niet gevonden in section#populair op {SCRAPE_URL}\n"
            f"  Sectie-HTML (eerste 400 tekens): {str(sectie_el)[:400]!r}\n"
            f"  → Controleer of de 'TOP 5 meest gelezen' ul aanwezig is."
        )

    # ── Items zoeken ─────────────────────────────────────────────────
    items = lijst.select('li a.most-read-item')
    if not items:
        raise ValueError(
            f"[{NAAM}] Geen 'li a.most-read-item' in ul.most-read-content-cover op {SCRAPE_URL}\n"
            f"  Lijst-HTML (eerste 400 tekens): {str(lijst)[:400]!r}\n"
            f"  → Controleer of de item-klasse is gewijzigd."
        )

    print(f"  ✓ {len(items)} items gevonden")

    # ── Artikelen verwerken ──────────────────────────────────────────
    artikelen   = []
    geziene_ids = set()

    for positie, link in enumerate(items[:TOP], start=1):
        href = link.get('href', '')
        artikel_url = href if href.startswith('http') else SCRAPE_URL + href

        titel_el = link.find('h4')
        if not titel_el:
            print(f"  ⚠ Item {positie}: geen h4-titel (url: {artikel_url}) — overgeslagen")
            continue

        ruwe_titel = titel_el.get_text(strip=True)
        if not ruwe_titel:
            print(f"  ⚠ Item {positie}: lege titel (url: {artikel_url}) — overgeslagen")
            continue

        # Geen numeriek ID → slug als pub_id (laatste URL-segment)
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
            f"[{NAAM}] 0 artikelen verwerkt uit {len(items)} items op {SCRAPE_URL}\n"
            f"  Zie de ⚠-waarschuwingen hierboven voor de oorzaak per item."
        )

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
