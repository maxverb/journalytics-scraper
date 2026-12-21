import asyncio
import re

from bs4 import BeautifulSoup

SITE_ID    = 'telegraaf_nl'
NAAM       = 'Telegraaf.nl'
SCRAPE_URL = 'https://www.telegraaf.nl/'
TOP        = 10


# ─── Helpers ──────────────────────────────────────────────────────────────────

def verwerk_titel(ruwe_titel: str) -> str:
    return ruwe_titel.strip()

def is_premium(el) -> bool:
    html = str(el)
    return 'premium' in html.lower() and (
        bool(el.find(attrs={'class': re.compile(r'premium', re.I)}))
        or bool(el.find(attrs={'data-premium': True}))
    )

def haal_publisher_id(url: str) -> str | None:
    match = re.search(r'/(\d+)\.html', url)
    return match.group(1) if match else None

def haal_sectie(url: str) -> str | None:
    match = re.match(r'https?://(?:www\.)?telegraaf\.nl/([^/?#]+)/', url)
    return match.group(1) if match else None

def _is_telegraaf_artikel_url(url: str) -> bool:
    return bool(url and 'telegraaf.nl' in url and re.search(r'/\d+\.html', url))

def _extraheer_titel(item) -> str:
    for tag in ('h3', 'h2', 'h4', 'h1'):
        el = item.find(tag)
        if el:
            t = el.get_text(strip=True)
            if t:
                return t
    for el in item.find_all(['span', 'p']):
        cls = ' '.join(el.get('class', []))
        if re.search(r'title|kop|heading|label', cls, re.I):
            t = el.get_text(strip=True)
            if 10 < len(t) < 300:
                return t
    kandidaten = [
        el.get_text(strip=True)
        for el in item.find_all(['span', 'p'])
        if 15 < len(el.get_text(strip=True)) < 300
    ]
    if kandidaten:
        return max(kandidaten, key=len)
    a = item.find('a', href=True)
    return a.get_text(strip=True) if a else ''


# ─── Fetcher: nodriver (omzeilt Cloudflare automatisch) ───────────────────────

async def _haal_op_async() -> str:
    import nodriver as uc

    browser = await uc.start(headless=True, lang='nl-NL')
    try:
        pagina = await browser.get(SCRAPE_URL)

        # Wacht tot Cloudflare-challenge klaar is (max 20s)
        for _ in range(20):
            await asyncio.sleep(1)
            html = await pagina.get_content()
            lage = html.lower()
            if any(s in lage for s in ['just a moment', 'enable javascript']):
                continue  # CF nog bezig
            if 'teaser-rank' in lage or 'meest gelezen' in lage:
                break
        else:
            html = await pagina.get_content()
    finally:
        browser.stop()

    return html


def _haal_telegraaf_op() -> BeautifulSoup:
    print(f"  [nodriver] Ophalen {NAAM} via Cloudflare-bypass...")
    html = asyncio.run(_haal_op_async())

    lage = html.lower()
    if any(s in lage for s in ['just a moment', 'ray id', 'you have been blocked',
                                'enable javascript and cookies']):
        raise PermissionError(
            "Cloudflare blokkering — nodriver kon de pagina niet laden. "
            "Update nodriver indien dit blijft: pip install -U nodriver"
        )

    print(f"  [nodriver] HTML ontvangen ({len(html):,} bytes)")
    return BeautifulSoup(html, 'html.parser')


# ─── Item-strategieën ─────────────────────────────────────────────────────────

def _zoek_meest_gelezen_container(soup):
    heading = soup.find(
        lambda t: t.name in ('h2', 'h3', 'h4', 'span', 'div', 'p')
        and t.get_text(strip=True).lower() == 'meest gelezen'
    )
    if not heading:
        return None
    return heading.find_parent(
        lambda t: t.name in ('div', 'section', 'aside') and t.find(['ol', 'ul'])
    )


def _zoek_items_via_data_testid(soup, container=None) -> list:
    zoek_in = container if container else soup
    items = zoek_in.find_all(
        lambda t: t.name == 'li'
        and re.search(r'teaser-rank-\d+', t.get('data-testid', ''))
    )
    if items:
        bron = 'meest-gelezen container' if container else 'hele pagina'
        print(f"  ✓ Strategie data-testid ({bron}): {len(items)} items")
    return items


def _zoek_items_via_meest_gelezen(soup) -> list:
    container = _zoek_meest_gelezen_container(soup)
    if not container:
        return []
    lijst = container.find(['ol', 'ul'])
    if not lijst:
        return []
    items = [li for li in lijst.find_all('li', recursive=False)
             if li.find('a', href=_is_telegraaf_artikel_url)]
    if items:
        print(f"  ✓ Strategie meest-gelezen: {len(items)} items")
    return items


def _zoek_items_via_ol_structuur(soup) -> list:
    for ol in soup.find_all(['ol', 'ul']):
        items = ol.find_all('li', recursive=False)
        artikel_links = [li for li in items if li.find('a', href=_is_telegraaf_artikel_url)]
        if len(artikel_links) >= 5:
            print(f"  ✓ Strategie ol-structuur: {len(artikel_links)} items")
            return artikel_links
    return []


# ─── Scraper ──────────────────────────────────────────────────────────────────

def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = _haal_telegraaf_op()

    mg_container = _zoek_meest_gelezen_container(soup)
    alle_items = (
        _zoek_items_via_data_testid(soup, container=mg_container)
        or _zoek_items_via_meest_gelezen(soup)
        or _zoek_items_via_ol_structuur(soup)
    )

    if not alle_items:
        testid_waarden = sorted({
            el.get('data-testid') for el in soup.find_all(attrs={'data-testid': True})
        })[:30]
        headings   = [t.get_text(strip=True) for t in soup.find_all(['h1', 'h2', 'h3'])][:10]
        body       = soup.find('body')
        body_tekst = body.get_text(' ', strip=True)[:400] if body else '(geen <body>)'
        raise ValueError(
            f"Geen 'Meest gelezen' items gevonden op {SCRAPE_URL}.\n"
            f"  Headings    : {headings}\n"
            f"  data-testid : {testid_waarden}\n"
            f"  Body-snippet: {body_tekst!r}"
        )

    artikelen   = []
    geziene_ids = set()

    for i, item in enumerate(alle_items[:TOP], start=1):
        a_el = item.find('a', href=_is_telegraaf_artikel_url) or item.find('a', href=True)
        if not a_el:
            continue

        url = a_el['href']
        if not url.startswith('http'):
            url = f"https://www.telegraaf.nl{url}"
        if not _is_telegraaf_artikel_url(url):
            continue

        pub_id = haal_publisher_id(url)
        if pub_id and pub_id in geziene_ids:
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        pos_match = re.search(r'(?:rank|position|rang)-(\d+)', item.get('data-testid', ''))
        positie   = int(pos_match.group(1)) if pos_match else i

        ruwe_titel = _extraheer_titel(item)
        if not ruwe_titel:
            continue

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
            "mogelijk HTML-structuur gewijzigd"
        )

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
