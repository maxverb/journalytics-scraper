import re

from browser import haal_pagina_op

SITE_ID    = 'telegraaf_nl'
NAAM       = 'Telegraaf.nl'
SCRAPE_URL = 'https://www.telegraaf.nl/'
TOP        = 10


# ─── Cleaning (inline) ────────────────────────────────────────────────────────

def verwerk_titel(ruwe_titel: str) -> str:
    return ruwe_titel.strip()

def is_premium(el) -> bool:
    html = str(el)
    return 'premium' in html.lower() and (
        bool(el.find(attrs={'class': re.compile(r'premium', re.I)}))
        or bool(el.find(attrs={'data-premium': True}))
    )

def haal_publisher_id(url: str) -> str | None:
    # Getal direct voor .html: /buitenland/titel/140061417.html → '140061417'
    match = re.search(r'/(\d+)\.html', url)
    return match.group(1) if match else None

def haal_sectie(url: str) -> str | None:
    # Eerste pad-segment na domein: /buitenland/... → 'buitenland'
    match = re.match(r'https?://(?:www\.)?telegraaf\.nl/([^/?#]+)/', url)
    return match.group(1) if match else None


# ─── Hulpfuncties ─────────────────────────────────────────────────────────────

def _extraheer_titel(item) -> str:
    """Titel zonder afhankelijkheid van gehashte CSS-klassen."""
    # 1) Heading-elementen
    for tag in ('h3', 'h2', 'h4', 'h1'):
        el = item.find(tag)
        if el:
            t = el.get_text(strip=True)
            if t:
                return t

    # 2) <span> of <p> waarvan de class iets 'titel'-achtigs bevat
    for el in item.find_all(['span', 'p']):
        cls = ' '.join(el.get('class', []))
        if re.search(r'title|kop|heading|label', cls, re.I):
            t = el.get_text(strip=True)
            if 10 < len(t) < 300:
                return t

    # 3) Langste directe tekst in een <span> of <p>
    kandidaten = [
        el.get_text(strip=True)
        for el in item.find_all(['span', 'p'])
        if 15 < len(el.get_text(strip=True)) < 300
    ]
    if kandidaten:
        return max(kandidaten, key=len)

    # 4) Fallback: volledige tekst van het <a>-element
    a = item.find('a', href=True)
    return a.get_text(strip=True) if a else ''


def _is_telegraaf_artikel_url(url: str) -> bool:
    return bool(url and 'telegraaf.nl' in url and re.search(r'/\d+\.html', url))


def _zoek_items_via_meest_gelezen(soup) -> list:
    """Strategie 1 – navigeer vanuit de 'Meest gelezen' heading naar de <ol>/<ul>."""
    heading = soup.find(
        lambda t: t.name in ('h2', 'h3', 'h4', 'span', 'div', 'p')
        and t.get_text(strip=True).lower() == 'meest gelezen'
    )
    if not heading:
        return []

    # Zoek de dichtstbijzijnde voorouder die een geordende of ongeordende lijst bevat
    container = heading.find_parent(
        lambda t: t.name == 'div' and t.find(['ol', 'ul'])
    )
    if not container:
        return []

    lijst = container.find(['ol', 'ul'])
    if not lijst:
        return []

    items = lijst.find_all('li', recursive=False)
    print(f"  ✓ Strategie 1 (meest-gelezen heading): {len(items)} items")
    return items


def _zoek_items_via_data_testid(soup) -> list:
    """Strategie 2 – data-testid patroon 'teaser-rank-N'."""
    items = soup.find_all(
        lambda t: t.name == 'li'
        and re.search(r'teaser-rank-\d+', t.get('data-testid', ''))
    )
    if items:
        print(f"  ✓ Strategie 2 (data-testid teaser-rank): {len(items)} items")
    return items


def _zoek_items_via_ol_structuur(soup) -> list:
    """Strategie 3 – <ol> met minstens 5 <li> items die elk een telegraaf-artikel linken."""
    for ol in soup.find_all(['ol', 'ul']):
        items = ol.find_all('li', recursive=False)
        if len(items) < 5:
            continue
        artikel_links = [
            li for li in items
            if li.find('a', href=_is_telegraaf_artikel_url)
        ]
        if len(artikel_links) >= 5:
            print(f"  ✓ Strategie 3 (ol-structuur): {len(artikel_links)} items")
            return artikel_links
    return []


def _zoek_items_via_ranked_divs(soup) -> list:
    """Strategie 4 – genummerde divs/secties met rank/positie data-attribuut."""
    kandidaten = soup.find_all(
        lambda t: t.name in ('li', 'div', 'article')
        and re.search(r'rank|position|rang|nummer', t.get('data-testid', ''), re.I)
    )
    if kandidaten:
        print(f"  ✓ Strategie 4 (rank-attribuut): {len(kandidaten)} items")
    return kandidaten


# ─── Scraper ──────────────────────────────────────────────────────────────────

def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = haal_pagina_op(SCRAPE_URL)

    # Probeer strategieën op volgorde van specificiteit
    alle_items = (
        _zoek_items_via_meest_gelezen(soup)
        or _zoek_items_via_data_testid(soup)
        or _zoek_items_via_ol_structuur(soup)
        or _zoek_items_via_ranked_divs(soup)
    )

    if not alle_items:
        # ── Uitgebreide diagnostiek bij volledige mislukking ──────────────────
        testid_waarden = sorted({
            el.get('data-testid') for el in soup.find_all(attrs={'data-testid': True})
        })[:30]

        alle_tags     = soup.find_all(True)
        headings      = [t.get_text(strip=True) for t in soup.find_all(['h1', 'h2', 'h3'])][:10]
        body          = soup.find('body')
        body_tekst    = body.get_text(' ', strip=True)[:400] if body else '(geen <body>)'
        title         = soup.title.get_text(strip=True) if soup.title else '(geen <title>)'
        noscript_els  = soup.find_all('noscript')

        # Bot/blokkering-signalen
        lage_html     = soup.get_text().lower()
        signalen = [s for s in (
            'captcha'          if 'captcha'          in lage_html else None,
            'access denied'    if 'access denied'    in lage_html else None,
            'blocked'          if 'blocked'          in lage_html else None,
            'just a moment'    if 'just a moment'    in lage_html else None,  # Cloudflare
            'ray id'           if 'ray id'           in lage_html else None,  # Cloudflare
            'enable javascript' if 'enable javascript' in lage_html else None,
            'didomi'           if 'didomi'           in lage_html else None,  # cookie-wall aanwezig
        ) if s]

        raise ValueError(
            f"Geen 'Meest gelezen' items gevonden op {SCRAPE_URL}.\n"
            f"  Paginatitel : {title}\n"
            f"  Totaal tags : {len(alle_tags)}\n"
            f"  <noscript>  : {len(noscript_els)} element(en)\n"
            f"  Headings    : {headings}\n"
            f"  data-testid : {testid_waarden}\n"
            f"  Signalen    : {signalen if signalen else 'geen'}\n"
            f"  Body-snippet: {body_tekst!r}"
        )

    # ── Verwerk items ─────────────────────────────────────────────────────────
    artikelen   = []
    geziene_ids = set()

    for i, item in enumerate(alle_items[:TOP], start=1):
        # Link ophalen
        a_el = item.find('a', href=_is_telegraaf_artikel_url)
        if not a_el:
            a_el = item.find('a', href=True)
        if not a_el:
            print(f"  ↩ Item {i}: geen <a href> gevonden")
            continue

        url = a_el['href']
        if not url.startswith('http'):
            url = f"https://www.telegraaf.nl{url}"

        if not _is_telegraaf_artikel_url(url):
            print(f"  ↩ Item {i}: geen geldig telegraaf-artikel URL ({url})")
            continue

        pub_id = haal_publisher_id(url)
        if pub_id and pub_id in geziene_ids:
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        # Positie: uit data-testid of telvolgorde
        pos_match = re.search(r'(?:rank|position|rang)-(\d+)', item.get('data-testid', ''))
        positie   = int(pos_match.group(1)) if pos_match else i

        # Titel
        ruwe_titel = _extraheer_titel(item)
        if not ruwe_titel:
            print(f"  ↩ Item {i}: geen titel gevonden voor {url}")
            continue

        # article_id via data-attribuut of publisher_id
        article_el = item.find('article') or item
        article_id = (article_el.get('data-article-id') if hasattr(article_el, 'get') else None) or pub_id

        artikelen.append({
            'positie':        positie,
            'titel':          verwerk_titel(ruwe_titel),
            'url':            url,
            'site_id':        SITE_ID,
            'uitgever':       SITE_ID,
            'collectie_id':   f'{SITE_ID}_meest_gelezen',
            'collectie_type': 'meest_gelezen',
            'scrape_url':     SCRAPE_URL,
            'premium':        is_premium(item),
            'publisher_id':   article_id,
            'sectie':         haal_sectie(url),
        })

    if not artikelen:
        raise ValueError(
            f"0 artikelen verwerkt uit {len(alle_items)} gevonden items — "
            f"mogelijk HTML-structuur gewijzigd"
        )

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
