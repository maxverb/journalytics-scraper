from bs4 import BeautifulSoup

COOKIE_SELECTORS = [
    "button#didomi-notice-agree-button",
    "button[data-testid='accept-all']",
    "button:has-text('Alles accepteren')",
    "button:has-text('Accepteer alles')",
    "button:has-text('Akkoord')",
    "button:has-text('Accepteer')",
]

def haal_pagina_op(url, wait_until='networkidle', wait_selector=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            locale='nl-NL',
        )
        pagina = context.new_page()
        pagina.goto(url, wait_until=wait_until, timeout=30000)
        for selector in COOKIE_SELECTORS:
            try:
                pagina.wait_for_selector(selector, timeout=3000)
                pagina.click(selector)
                print(f"  ✓ Cookie: {selector}")
                pagina.wait_for_load_state('networkidle', timeout=10000)
                break
            except:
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
