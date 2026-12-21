from urllib.parse import urlparse, urlunparse, parse_qs, urlencode
from bs4 import BeautifulSoup
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd

SITE_ID    = 'bnr_nl'
NAAM       = 'BNR'
SCRAPE_URL = 'https://www.bnr.nl/nieuws'
TOP        = 5


def strip_tracking(url):
    parsed = urlparse(url)
    params = {k: v for k, v in parse_qs(parsed.query).items() if not k.startswith('itm_')}
    schoon = parsed._replace(query=urlencode(params, doseq=True))
    return urlunparse(schoon)


def _haal_bnr_op() -> BeautifulSoup:
    """
    Haalt BNR op via Playwright en wacht expliciet op de TopRead-sectie.
    networkidle wordt vermeden — BNR heeft doorlopende polling die dat blokkeert.
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'
            ),
            locale='nl-NL',
        )
        pagina = context.new_page()
        pagina.goto(SCRAPE_URL, wait_until='domcontentloaded', timeout=30000)

        # Wacht tot de TopRead-sectie zichtbaar is in de DOM
        try:
            pagina.wait_for_selector('section[class*="top-read"]', timeout=15000)
        except Exception:
            pass  # HTML toch ophalen, diagnostiek volgt in scrape()

        html = pagina.content()
        browser.close()

    return BeautifulSoup(html, 'html.parser')


def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = _haal_bnr_op()

    # Directe selector op de bekende structuur
    widget = soup.find('section', class_=lambda c: c and any('top-read' in cls for cls in c))

    if not widget:
        # Fallback: heading 'Meest gelezen' + <ul>
        for el in soup.find_all(['section', 'aside']):
            heading = el.find(
                lambda t: t.name in ('h2', 'h3', 'h4')
                and 'meest gelezen' in t.get_text(strip=True).lower()
            )
            if heading and el.find('ul'):
                widget = el
                break

    if not widget:
        headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3', 'h4'])][:10]
        print(f"  ✗ TopRead widget niet gevonden. Headings: {headings}")
        return []

    items = widget.select('ul > li')
    if not items:
        print(f"  ✗ Geen <li> in widget")
        return []

    print(f"  ✓ {len(items)} items gevonden")

    artikelen   = []
    geziene_ids = set()

    for positie, item in enumerate(items[:TOP], start=1):
        link = item.select_one('a[href]')
        if not link:
            continue

        titel_el = link.select_one('h3')
        if not titel_el:
            continue
        ruwe_titel = titel_el.get_text(strip=True)

        url = strip_tracking(link.get('href', ''))
        if not url.startswith('http'):
            url = f"https://www.bnr.nl{url}"

        pub_id = link.get('data-article-id', '')

        parsed = urlparse(url)
        delen  = [d for d in parsed.path.strip('/').split('/') if d]
        sectie = delen[1] if len(delen) > 1 else delen[0] if delen else ''

        if pub_id and pub_id in geziene_ids:
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        artikelen.append({
            'positie':         positie,
            'titel':           verwerk_titel(ruwe_titel),
            'url':             url,
            'site_id':         SITE_ID,
            'uitgever':        SITE_ID,
            'collectie_id':    f'{SITE_ID}_meest_gelezen',
            'collectie_type':  'meest_gelezen',
            'scrape_url':      SCRAPE_URL,
            'premium':         is_premium(ruwe_titel),
            'publicatie_tijd': haal_publicatie_tijd(ruwe_titel),
            'publisher_id':    pub_id,
            'sectie':          sectie,
        })

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
