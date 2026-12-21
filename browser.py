from bs4 import BeautifulSoup

COOKIE_SELECTORS = [
    "button#didomi-notice-agree-button",
    "button[data-testid='accept-all']",
    "button:has-text('Alles accepteren')",
    "button:has-text('Accepteer alles')",
    "button:has-text('Akkoord')",
    "button:has-text('Accepteer')",
]

_CF_MARKERS = ('Beveiliging wordt geverifieerd', 'Just a moment', 'Checking your browser')


def haal_pagina_op(url, wait_until='domcontentloaded', wait_selector=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=['--disable-blink-features=AutomationControlled'],
        )
        context = browser.new_context(
            user_agent=(
                'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'
            ),
            locale='nl-NL',
            viewport={'width': 1280, 'height': 800},
        )
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        pagina = context.new_page()
        pagina.goto(url, wait_until=wait_until, timeout=30000)

        # Wacht tot Cloudflare-challenge klaar is en doorgestuurd wordt naar de echte site
        for _ in range(8):
            html_check = pagina.content()
            if any(m in html_check for m in _CF_MARKERS):
                pagina.wait_for_timeout(2500)
            else:
                break

        # Zorg dat de echte pagina volledig geladen is na een eventuele redirect
        try:
            pagina.wait_for_load_state('networkidle', timeout=15000)
        except Exception:
            pass

        for selector in COOKIE_SELECTORS:
            try:
                pagina.wait_for_selector(selector, timeout=3000)
                pagina.click(selector)
                print(f"  ✓ Cookie: {selector}")
                pagina.wait_for_load_state('networkidle', timeout=10000)
                break
            except Exception:
                continue
        if wait_selector:
            try:
                pagina.wait_for_selector(wait_selector, timeout=15000)
            except Exception:
                print(f"  ⚠ wait_selector '{wait_selector}' niet gevonden binnen 15s — toch doorgaan")
        pagina.wait_for_timeout(2000)
        html = pagina.content()
        browser.close()
    return BeautifulSoup(html, 'html.parser')
