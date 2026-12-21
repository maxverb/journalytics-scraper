from urllib.parse import urlparse
from bs4 import BeautifulSoup
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd

SITE_ID    = 'nrc_nl'
NAAM       = 'NRC'
SCRAPE_URL = 'https://www.nrc.nl'
TOP        = 10


def _haal_nrc_op() -> BeautifulSoup:
    """
    Haalt NRC op via Playwright en wacht expliciet op de most-read sectie.
    networkidle wordt vermeden — NRC heeft doorlopende requests die dat blokkeren.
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

        for selector in [
            "button#didomi-notice-agree-button",
            "button[data-testid='accept-all']",
            "button:has-text('Alles accepteren')",
            "button:has-text('Accepteer alles')",
            "button:has-text('Akkoord')",
        ]:
            try:
                pagina.wait_for_selector(selector, timeout=3000)
                pagina.click(selector)
                break
            except Exception:
                continue

        try:
            pagina.wait_for_selector('section[data-type="most-read"]', timeout=15000)
        except Exception:
            pass

        html = pagina.content()
        browser.close()

    return BeautifulSoup(html, 'html.parser')


def scrape():
    print(f"  Ophalen {NAAM}...")
    soup = _haal_nrc_op()

    widget = soup.find('section', attrs={'data-type': 'most-read'})
    if not widget:
        print("  ✗ Sectie 'most-read' niet gevonden")
        return []

    items = widget.select('li.photo-articles__item')
    if not items:
        print("  ✗ Geen li items in widget")
        return []

    print(f"  ✓ {len(items)} items in Meest gelezen widget")

    artikelen = []
    geziene_ids = set()

    for positie, item in enumerate(items[:TOP], start=1):
        titel_el = item.select_one('h5.photo-articles__headline')
        if not titel_el:
            continue
        ruwe_titel = titel_el.get_text(strip=True)

        link = item.select_one('a')
        if not link:
            continue
        url = link.get('href', '')
        if not url.startswith('http'):
            url = f"https://www.nrc.nl{url}"

        parsed = urlparse(url)
        delen  = parsed.path.strip('/').split('/')
        sectie = delen[0] if delen else ''
        pub_id = delen[-1].rsplit('-', 1)[-1] if delen else ''

        if pub_id and pub_id in geziene_ids:
            continue
        if pub_id:
            geziene_ids.add(pub_id)

        premium = bool(item.select_one('.premium')) or is_premium(ruwe_titel)

        artikelen.append({
            'positie':         positie,
            'titel':           verwerk_titel(ruwe_titel),
            'url':             url,
            'site_id':         SITE_ID,
            'uitgever':        SITE_ID,
            'collectie_id':    f'{SITE_ID}_meest_gelezen',
            'collectie_type':  'meest_gelezen',
            'scrape_url':      SCRAPE_URL,
            'premium':         premium,
            'publicatie_ijd':  haal_publicatie_tijd(ruwe_titel),
            'publisher_id':    pub_id,
            'sectie':          sectie,
        })

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
