import re
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

SITE_ID    = 'omroepbrabant_nl'
NAAM       = 'Omroep Brabant'
BASIS_URL  = 'https://www.omroepbrabant.nl'
SCRAPE_URL = 'https://www.omroepbrabant.nl'
TOP        = 5

_ID_RE = re.compile(r'/nieuws/(\d+)/')


def _haal_publisher_id(url: str) -> str | None:
    m = _ID_RE.search(url)
    return m.group(1) if m else None


def scrape():
    print(f"  Ophalen {NAAM} ({SCRAPE_URL})...")
    soup = haal_pagina_op(SCRAPE_URL)

    # ── Widget zoeken ────────────────────────────────────────────────────
    # Klassen zijn CSS-modules met hash-suffix, bv. popular-articles_popular-articles__VoaME
    # → gebruik partial matching op de stabiele prefix
    widget = soup.find('section', class_=lambda c: c and 'popular-articles_popular' in ' '.join(c))
    if not widget:
        # Fallback: zoek via de h2-tekst
        heading = soup.find('h2', string=re.compile(r'Meest gelezen', re.I))
        if heading:
            widget = heading.find_parent('section')

    if not widget:
        populair_els = [
            ' '.join(el.get('class', []))
            for el in soup.find_all(class_=re.compile(r'popular'))
        ]
        headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])][:6]
        raise ValueError(
            f"[{NAAM}] 'section.popular-articles' niet gevonden op {SCRAPE_URL}\n"
            f"  popular-* elementen: {populair_els[:6] or '(geen)'}\n"
            f"  H2/H3 headings:      {headings or '(geen)'}\n"
            f"  → Controleer of de CSS-module-namen zijn veranderd of de widget is verwijderd."
        )

    # ── Items zoeken ─────────────────────────────────────────────────────
    ul = widget.find('ul')
    items = ul.find_all('li') if ul else []
    if not items:
        raise ValueError(
            f"[{NAAM}] Geen <li> in de <ul> van de 'Meest gelezen' widget op {SCRAPE_URL}\n"
            f"  Widget-HTML (eerste 400 tekens): {str(widget)[:400]!r}\n"
            f"  → Controleer of de ul aanwezig is of de widget is verwijderd."
        )

    print(f"  ✓ {len(items)} items gevonden")

    # ── Artikelen verwerken ──────────────────────────────────────────────
    artikelen   = []
    geziene_ids = set()

    for positie, item in enumerate(items[:TOP], start=1):
        # Primair: CSS-module klasse (hash-suffix verandert, prefix is stabiel)
        link = item.find('a', class_=lambda c: c and 'popular-articles_link' in ' '.join(c))
        # Fallback: elke a met href in het li-element
        if not link:
            link = item.find('a', href=True)
        if not link:
            print(f"  ⚠ Item {positie}: geen link — overgeslagen")
            continue

        titel_el = item.find(class_=lambda c: c and 'popular-articles_text' in ' '.join(c))
        # Fallback: tekst uit de link zelf
        ruwe_titel = titel_el.get_text(strip=True) if titel_el else link.get_text(strip=True)
        if not ruwe_titel:
            print(f"  ⚠ Item {positie}: lege titel — overgeslagen")
            continue

        href = link.get('href', '')
        artikel_url = BASIS_URL.rstrip('/') + '/' + href.lstrip('/') if not href.startswith('http') else href

        pub_id = _haal_publisher_id(artikel_url)
        if not pub_id:
            print(f"  ⚠ Item {positie}: geen numeriek ID in URL '{artikel_url}'")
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
            'uitgever':       'omroepbrabant_nl',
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
