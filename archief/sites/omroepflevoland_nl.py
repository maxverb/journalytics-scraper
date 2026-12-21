import re
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

SITE_ID    = 'omroepflevoland_nl'
NAAM       = 'Omroep Flevoland'
BASIS_URL  = 'https://www.omroepflevoland.nl'
SCRAPE_URL = 'https://www.omroepflevoland.nl'
TOP        = 5

_TENTACLE_RE = re.compile(r'^(\d+)-')
_ID_RE       = re.compile(r'/nieuws/(\d+)/')


def _haal_publisher_id(link_el, url: str) -> str | None:
    # Voorkeur: tentacle-id attribuut (bv. "462990-ce" → "462990")
    tentacle = link_el.get('tentacle-id', '')
    m = _TENTACLE_RE.match(tentacle)
    if m:
        return m.group(1)
    # Fallback: numeriek ID uit URL
    m = _ID_RE.search(url)
    return m.group(1) if m else None


def scrape():
    print(f"  Ophalen {NAAM} ({SCRAPE_URL})...")
    soup = haal_pagina_op(SCRAPE_URL)

    # ── Widget zoeken via h3 "Meest gelezen" ────────────────────────────
    heading = soup.find('h3', string=re.compile(r'Meest gelezen', re.I))
    if not heading:
        headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])][:8]
        raise ValueError(
            f"[{NAAM}] h3 'Meest gelezen' niet gevonden op {SCRAPE_URL}\n"
            f"  Beschikbare H2/H3: {headings or '(geen)'}\n"
            f"  → Controleer of de widget-naam is gewijzigd of de pagina offline is."
        )

    # De ul.list__cards staat als volgend sibling of binnen hetzelfde parent-blok
    widget_parent = heading.find_parent()
    lijst = widget_parent.find('ul', class_='list__cards') if widget_parent else None
    if not lijst:
        # Eén niveau hoger proberen
        widget_parent = heading.find_parent().find_parent() if widget_parent else None
        lijst = widget_parent.find('ul', class_='list__cards') if widget_parent else None

    if not lijst:
        raise ValueError(
            f"[{NAAM}] 'ul.list__cards' niet gevonden na h3 'Meest gelezen' op {SCRAPE_URL}\n"
            f"  Parent-HTML (eerste 400 tekens): {str(heading.find_parent())[:400]!r}\n"
            f"  → Controleer of de ul-klasse is gewijzigd."
        )

    # ── Items zoeken ─────────────────────────────────────────────────────
    items = lijst.find_all('li', recursive=False)
    if not items:
        raise ValueError(
            f"[{NAAM}] Geen <li> in ul.list__cards op {SCRAPE_URL}\n"
            f"  Lijst-HTML (eerste 400 tekens): {str(lijst)[:400]!r}"
        )

    print(f"  ✓ {len(items)} items gevonden")

    # ── Artikelen verwerken ──────────────────────────────────────────────
    artikelen   = []
    geziene_ids = set()

    for positie, item in enumerate(items[:TOP], start=1):
        link = item.find('a', class_='card')
        if not link:
            print(f"  ⚠ Item {positie}: geen 'a.card' — overgeslagen")
            continue

        titel_el = link.find('h5')
        if not titel_el:
            print(f"  ⚠ Item {positie}: geen <h5> (href: {link.get('href', '?')}) — overgeslagen")
            continue

        ruwe_titel = titel_el.get_text(strip=True)
        if not ruwe_titel:
            print(f"  ⚠ Item {positie}: lege titel — overgeslagen")
            continue

        href = link.get('href', '')
        artikel_url = BASIS_URL.rstrip('/') + '/' + href.lstrip('/') if not href.startswith('http') else href

        pub_id = _haal_publisher_id(link, artikel_url)
        if not pub_id:
            print(f"  ⚠ Item {positie}: geen pub_id gevonden (URL: '{artikel_url}')")
        if pub_id and pub_id in geziene_ids:
            print(f"  ⚠ Item {positie}: duplicaat pub_id '{pub_id}' — overgeslagen")
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        artikelen.append({
            'positie':        positie,
            'titel':          verwerk_titel(ruwe_titel),
            'url':            artikel_url,
            'site_id':        SITE_ID,
            'uitgever':       'omroepflevoland_nl',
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
