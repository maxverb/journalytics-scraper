"""Scraper voor RTV Dordrecht (rtvdordrecht.nl).

Widget: 'Meest gelezen' sectie op de homepage.
Structuur: custom backend; div.article-list-item met h4 > a[href].
Slechts 3 items beschikbaar in de widget.
"""
import re
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

SITE_ID    = 'rtvdordrecht_nl'
NAAM       = 'RTV Dordrecht'
SCRAPE_URL = 'https://www.rtvdordrecht.nl'
TOP        = 5

_RETURN_RE = re.compile(r'\?return=\d+$')


def scrape():
    print(f"  Ophalen {NAAM} ({SCRAPE_URL})...")
    soup = haal_pagina_op(SCRAPE_URL, wait_selector='div.article-list-item')

    # ── Widget zoeken ────────────────────────────────────────────────
    # <div class="category-heading"><h2>Meest gelezen</h2></div>
    heading = next(
        (h for h in soup.find_all('h2')
         if 'meest gelezen' in h.get_text(strip=True).lower()),
        None,
    )
    if not heading:
        headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])][:6]
        raise ValueError(
            f"[{NAAM}] 'Meest gelezen' heading niet gevonden op {SCRAPE_URL}\n"
            f"  H2/H3 headings op pagina: {headings or '(geen)'}\n"
            f"  → Controleer of de widget aanwezig is of de heading-tekst is gewijzigd."
        )

    # Omhoog naar de section/div die ook de artikel-items bevat
    container = heading.find_parent('section') or heading.find_parent('div')
    if not container:
        raise ValueError(
            f"[{NAAM}] Geen parent-container gevonden rondom de 'Meest gelezen' heading op {SCRAPE_URL}"
        )

    # ── Items zoeken ─────────────────────────────────────────────────
    items = container.select('div.article-list-item')
    if not items:
        raise ValueError(
            f"[{NAAM}] Geen 'div.article-list-item' in de Meest gelezen sectie op {SCRAPE_URL}\n"
            f"  Container-HTML (eerste 400 tekens): {str(container)[:400]!r}\n"
            f"  → Controleer of de item-klasse is gewijzigd."
        )

    print(f"  ✓ {len(items)} items gevonden")

    # ── Artikelen verwerken ──────────────────────────────────────────
    artikelen   = []
    geziene_ids = set()

    for positie, item in enumerate(items[:TOP], start=1):
        link = item.select_one('h4 a[href]')
        if not link:
            print(f"  ⚠ Item {positie}: geen 'h4 > a' — overgeslagen")
            continue

        href = link.get('href', '')
        # Verwijder ?return=N suffix
        href = _RETURN_RE.sub('', href)
        artikel_url = href if href.startswith('http') else SCRAPE_URL + href

        ruwe_titel = link.get_text(strip=True)
        if not ruwe_titel:
            print(f"  ⚠ Item {positie}: lege titel (url: {artikel_url}) — overgeslagen")
            continue

        # Geen numeriek ID in URL-structuur → gebruik slug als pub_id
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
