from bs4 import BeautifulSoup

COOKIE_SELECTORS = [
    "button#didomi-notice-agree-button",
    # Didomi via iframe (Telegraaf plaatst de CMP soms in een iframe)
    "iframe[title*='didomi'] >> button#didomi-notice-agree-button",
    "button[data-testid='accept-all']",
    "button:has-text('Alles accepteren')",
    "button:has-text('Accepteer alles')",
    "button:has-text('Akkoord')",
    "button:has-text('Accepteer')",
]

def haal_pagina_op(url, wait_until='networkidle'):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            locale='nl-NL',
            viewport={'width': 1280, 'height': 900},
        )
        # Blokkeer tracking-pixels en advertentie-netwerken om laadtijd te verkorten
        context.route(
            "**/{doubleclick,googlesyndication,googletagmanager,facebook,scorecardresearch}**",
            lambda r: r.abort(),
        )
        pagina = context.new_page()
        pagina.goto(url, wait_until=wait_until, timeout=45000)

        cookie_geklikt = False
        for selector in COOKIE_SELECTORS:
            try:
                pagina.wait_for_selector(selector, timeout=3000)
                pagina.click(selector)
                print(f"  ✓ Cookie: {selector}")
                pagina.wait_for_load_state('networkidle', timeout=15000)
                cookie_geklikt = True
                break
            except:
                continue

        if not cookie_geklikt:
            print("  ⚠ Geen cookie-knop gevonden — pagina laden zonder acceptatie")

        # Scroll naar beneden zodat lazy-loaded content (meest gelezen widget) inlaadt
        pagina.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
        pagina.wait_for_timeout(3000)

        html = pagina.content()
        browser.close()
    return BeautifulSoup(html, 'html.parser')
