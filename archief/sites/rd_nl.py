"""Scraper voor Reformatorisch Dagblad (rd.nl).

Widget: 'Best gewaardeerd' (ul#panel-1) — behandeld als meest gelezen.
Structuur: Tailwind-frontend; tentacle-id op <a> bevat artikel-ID.
"""
from browser import haal_pagina_op
from cleaning import verwerk_titel

SITE_ID    = 'rd_nl'
NAAM       = 'Reformatorisch Dagblad'
SCRAPE_URL = 'https://www.rd.nl'
TOP        = 5


def scrape():
    print(f"  Ophalen {NAAM} ({SCRAPE_URL})...")
    soup = haal_pagina_op(SCRAPE_URL)

    # ── Widget zoeken ────────────────────────────────────────────────
    lijst = soup.select_one('ul#panel-1')
    if not lijst:
        headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])][:6]
        raise ValueError(
            f"[{NAAM}] 'ul#panel-1' niet gevonden op {SCRAPE_URL}\n"
            f"  H2/H3 headings: {headings or '(geen)'}\n"
            f"  → Controleer of de 'best gewaardeerd' widget aanwezig is of het id is gewijzigd."
        )

    # ── Items zoeken ─────────────────────────────────────────────────
    items = [li for li in lijst.find_all('li', recursive=False) if li.find('a', href=True)]
    if not items:
        raise ValueError(
            f"[{NAAM}] Geen <li>-items met link gevonden in ul#panel-1 op {SCRAPE_URL}"
        )

    print(f"  ✓ {len(items)} items gevonden")

    # ── Artikelen verwerken ──────────────────────────────────────────
    artikelen   = []
    geziene_ids = set()

    for positie, item in enumerate(items[:TOP], start=1):
        link = item.select_one('a[href]')
        if not link:
            print(f"  ⚠ Item {positie}: geen link — overgeslagen")
            continue

        href = link.get('href', '')
        artikel_url = href if href.startswith('http') else SCRAPE_URL + href

        # Titel: <p> met class 'font-antiqua' (custom font-klasse, stabiel)
        titel_el = item.select_one('p.font-antiqua')
        if not titel_el:
            print(f"  ⚠ Item {positie}: geen titel (url: {artikel_url}) — overgeslagen")
            continue

        ruwe_titel = titel_el.get_text(strip=True)
        if not ruwe_titel:
            print(f"  ⚠ Item {positie}: lege titel — overgeslagen")
            continue

        # Publisher ID: tentacle-id="1141538-51" → eerste deel vóór '-'
        tentacle = link.get('tentacle-id', '')
        pub_id   = tentacle.split('-')[0] if tentacle else None

        if pub_id and pub_id in geziene_ids:
            print(f"  ⚠ Item {positie}: duplicaat pub_id '{pub_id}' — overgeslagen")
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        # Sectie: eerste <p> in de link-div (bv. "Economie", "Politiek")
        alle_p = link.select('div p')
        sectie = alle_p[0].get_text(strip=True).lower() if alle_p else None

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
            'sectie':         sectie,
        })

    if not artikelen:
        raise ValueError(
            f"[{NAAM}] 0 artikelen verwerkt uit {len(items)} items op {SCRAPE_URL}\n"
            f"  Zie de ⚠-waarschuwingen hierboven voor de oorzaak per item."
        )

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
