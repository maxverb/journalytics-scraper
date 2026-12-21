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

        # Wacht tot minstens één artikel-link in de TopRead-sectie zichtbaar is
        try:
            pagina.wait_for_selector(
                'section[class*="top-read"] ul li a[data-article-id]',
                timeout=20000,
            )
        except Exception:
            pass  # HTML toch ophalen, diagnostiek volgt in scrape()

        html = pagina.content()
        browser.close()

    return BeautifulSoup(html, 'html.parser')


def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = _haal_bnr_op()

    # Strategie 1: directe CSS-selector op section[class*="top-read"]
    widget = soup.select_one('section[class*="top-read"]')

    # Strategie 2: fallback via heading-tekst
    if not widget:
        for el in soup.find_all(['section', 'aside', 'div']):
            h = el.find(lambda t: t.name in ('h2', 'h3', 'h4')
                        and 'meest gelezen' in t.get_text(strip=True).lower())
            if h and el.find('ul'):
                widget = el
                break

    if not widget:
        headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3', 'h4'])][:10]
        classes  = sorted({
            cls
            for el in soup.find_all('section')
            for cls in el.get('class', [])
        })[:20]
        raise ValueError(
            f"TopRead widget niet gevonden op {SCRAPE_URL}.\n"
            f"  Headings : {headings}\n"
            f"  Section-classes: {classes}"
        )

    # Artikelen zitten als: ul > li > a[data-article-id] > h3
    links = widget.select('ul li a[data-article-id]')

    if not links:
        # Toon widget-HTML voor diagnose (eerste 500 tekens)
        raise ValueError(
            f"Widget gevonden maar geen a[data-article-id] links.\n"
            f"  Widget-HTML: {str(widget)[:500]!r}"
        )

    print(f"  ✓ {len(links)} links gevonden")

    artikelen   = []
    geziene_ids = set()

    for positie, link in enumerate(links[:TOP], start=1):
        url = strip_tracking(link.get('href', ''))
        if not url.startswith('http'):
            url = f"https://www.bnr.nl{url}"

        titel_el = link.select_one('h3')
        if not titel_el:
            continue
        ruwe_titel = titel_el.get_text(strip=True)
        if not ruwe_titel:
            continue

        pub_id = link.get('data-article-id', '')
        if pub_id and pub_id in geziene_ids:
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        parsed = urlparse(url)
        delen  = [d for d in parsed.path.strip('/').split('/') if d]
        sectie = delen[1] if len(delen) > 1 else delen[0] if delen else ''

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

    if not artikelen:
        raise ValueError(
            f"0 artikelen verwerkt uit {len(links)} gevonden links — "
            "titels of hrefs ontbreken"
        )

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
