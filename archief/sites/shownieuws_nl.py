"""Scraper voor Shownieuws (shownieuws.nl) — Talpa Network.

Widget: 'Populair' (top 5) op de homepage.
Structuur: MUI/Emotion CSS-in-JS frontend (Talpa WebX platform).
  - Klassen zoals e1my8mqd0 zijn build-time gegenereerd en kunnen wijzigen.
  - Navigeer via de h3-heading met tekst 'Populair', niet via klassen.
Geen numeriek artikel-ID in URL → URL-slug wordt als pub_id gebruikt.
"""
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

SITE_ID    = 'shownieuws_nl'
NAAM       = 'Shownieuws'
SCRAPE_URL = 'https://www.shownieuws.nl'
TOP        = 5


def scrape():
    print(f"  Ophalen {NAAM} ({SCRAPE_URL})...")
    soup = haal_pagina_op(SCRAPE_URL)

    # ── Widget zoeken ────────────────────────────────────────────────
    # Zoek h3 met tekst 'Populair' — stabieler dan MUI/Emotion klassen
    heading = next(
        (h for h in soup.find_all('h3')
         if h.get_text(strip=True).lower() == 'populair'),
        None,
    )
    if not heading:
        headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])][:8]
        raise ValueError(
            f"[{NAAM}] 'Populair' h3-heading niet gevonden op {SCRAPE_URL}\n"
            f"  H2/H3 headings op pagina: {headings or '(geen)'}\n"
            f"  → Controleer of de widget aanwezig is of de heading-tekst is gewijzigd.\n"
            f"  → Let op: MUI/Emotion klassen (e1my8mqd*) kunnen na rebuild wijzigen."
        )

    # Stap omhoog naar de container-div die ook de items bevat
    container = heading.find_parent('div')
    if not container:
        raise ValueError(
            f"[{NAAM}] Geen parent-div gevonden rondom de 'Populair' heading op {SCRAPE_URL}"
        )

    # ── Items zoeken ─────────────────────────────────────────────────
    # Elk item is een <a href> met een <h6> als titel erin
    links = [a for a in container.find_all('a', href=True) if a.find('h6')]
    if not links:
        raise ValueError(
            f"[{NAAM}] Geen 'a[href] > h6' items gevonden in de Populair-widget op {SCRAPE_URL}\n"
            f"  Container-HTML (eerste 400 tekens): {str(container)[:400]!r}\n"
            f"  → Controleer of de item-structuur is gewijzigd (Talpa WebX rebuild?)."
        )

    print(f"  ✓ {len(links)} items gevonden")

    # ── Artikelen verwerken ──────────────────────────────────────────
    artikelen   = []
    geziene_ids = set()

    for positie, link in enumerate(links[:TOP], start=1):
        href = link.get('href', '')
        artikel_url = href if href.startswith('http') else SCRAPE_URL + href

        titel_el = link.find('h6')
        if not titel_el:
            print(f"  ⚠ Item {positie}: geen h6-titel (url: {artikel_url}) — overgeslagen")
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
            f"[{NAAM}] 0 artikelen verwerkt uit {len(links)} links op {SCRAPE_URL}\n"
            f"  Zie de ⚠-waarschuwingen hierboven voor de oorzaak per item."
        )

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
