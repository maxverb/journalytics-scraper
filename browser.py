"""Eén gedeelde browser voor de hele scrape-ronde.

Vroeger startte elke pagina een eigen browser en wachtte tot 18 seconden op cookieknoppen.
Nu blijft één browser open: cookietoestemming hoeft per domein maar één keer, afbeeldingen,
video en lettertypen worden niet geladen, en een pagina is klaar zodra de lijst er staat.
"""
import os
import time
from urllib.parse import urlparse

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
_ZWARE_BRONNEN = {'image', 'media', 'font'}

# Zelfde opbouw als voorheen, maar met het versienummer van de browser die echt draait,
# zodat de sites geen verouderde Chrome zien.
_USER_AGENT = (
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
    'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{versie}.0.0.0 Safari/537.36'
)

LAAD_TIMEOUT_MS = int(os.environ.get('JL_LAAD_TIMEOUT_MS', '25000'))
RUST_TIMEOUT_MS = int(os.environ.get('JL_RUST_TIMEOUT_MS', '8000'))
SELECTOR_TIMEOUT_MS = int(os.environ.get('JL_SELECTOR_TIMEOUT_MS', '10000'))

_actieve_sessie = None


def _domein(url):
    """'https://www.ad.nl/delft' → 'ad.nl' (genoeg om cookietoestemming per site te onthouden)."""
    host = (urlparse(url).hostname or '').lower()
    delen = host.split('.')
    return '.'.join(delen[-2:]) if len(delen) >= 2 else host


class BrowserSessie:
    """Houdt één browser en één browsercontext open voor alle pagina's van een ronde."""

    def __init__(self):
        self._pw = None
        self._browser = None
        self._context = None
        # per domein: 'ja' = toestemming gegeven, 'nee' = nog geen cookiemelding gezien
        self._toestemming = {}
        # de laatst opgehaalde pagina, om te kunnen bewaren als een bron niets oplevert
        self.laatste = None

    def __enter__(self):
        global _actieve_sessie
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        opties = {
            'headless': True,
            'args': ['--disable-blink-features=AutomationControlled'],
        }
        # Alleen voor lokaal testen: een al geïnstalleerde Chrome gebruiken.
        if os.environ.get('JL_CHROME_PAD'):
            opties['executable_path'] = os.environ['JL_CHROME_PAD']
        self._browser = self._pw.chromium.launch(**opties)
        hoofdversie = (self._browser.version or '131').split('.')[0]
        self._context = self._browser.new_context(
            user_agent=_USER_AGENT.format(versie=hoofdversie),
            locale='nl-NL',
            timezone_id='Europe/Amsterdam',
            viewport={'width': 1280, 'height': 800},
        )
        self._context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        self._context.route('**/*', self._filter)
        _actieve_sessie = self
        return self

    def __exit__(self, *exc):
        global _actieve_sessie
        _actieve_sessie = None
        for sluit in (
            lambda: self._context and self._context.close(),
            lambda: self._browser and self._browser.close(),
            lambda: self._pw and self._pw.stop(),
        ):
            try:
                sluit()
            except Exception:
                pass
        return False

    @staticmethod
    def _filter(route):
        try:
            if route.request.resource_type in _ZWARE_BRONNEN:
                route.abort()
            else:
                route.continue_()
        except Exception:
            pass

    def vergeet_toestemming(self, url):
        """Bij een tweede poging opnieuw naar de cookiemelding zoeken."""
        self._toestemming.pop(_domein(url), None)

    def _cookies(self, pagina, url, wait_selector=None):
        domein = _domein(url)
        status = self._toestemming.get(domein)
        elders = _domein(pagina.url) != domein  # doorgestuurd naar een toestemmingspagina
        if status == 'ja' and not elders:
            return
        if elders:
            budget = 9.0
        elif status == 'nee':
            # Op dit domein zagen we eerder geen cookiemelding. Staat de lijst er al,
            # dan kijken we nog één keer snel; anders kort wachten.
            budget = 1.5
            try:
                if wait_selector and pagina.query_selector(wait_selector):
                    budget = 0.0
            except Exception:
                pass
        else:
            budget = 4.0

        einde = time.monotonic() + budget
        while True:
            for selector in COOKIE_SELECTORS:
                try:
                    knop = pagina.locator(selector).first
                    if knop.is_visible():
                        knop.click(timeout=3000)
                        print(f"  ✓ Cookie: {selector}")
                        try:
                            pagina.wait_for_load_state('networkidle', timeout=RUST_TIMEOUT_MS)
                        except Exception:
                            pass
                        self._toestemming[domein] = 'ja'
                        return
                except Exception:
                    continue
            if time.monotonic() >= einde:
                break
            pagina.wait_for_timeout(300)
        self._toestemming[domein] = 'nee'

    def haal(self, url, wait_until='domcontentloaded', wait_selector=None, klaar_bij_selector=False,
             geef_op_bij=None):
        """Haalt een pagina op en geeft de HTML terug als BeautifulSoup.

        wait_selector       wacht tot dit element er staat (de lijst die we willen lezen)
        klaar_bij_selector  True: zodra het element er staat is de pagina klaar. Alleen
                            gebruiken als de lijst in één keer op de pagina komt.
        geef_op_bij         stuk van een adres. Springt de pagina daarheen (bijvoorbeeld '/auth/'
                            bij een inlogcontrole), dan komt de lijst niet meer en heeft wachten
                            geen zin: de pagina wordt meteen teruggegeven zoals hij is.
        """
        pagina = self._context.new_page()
        try:
            pagina.goto(url, wait_until=wait_until, timeout=LAAD_TIMEOUT_MS)

            # Wacht tot een Cloudflare-controle klaar is en doorstuurt naar de echte site
            for _ in range(8):
                if any(m in pagina.content() for m in _CF_MARKERS):
                    pagina.wait_for_timeout(2500)
                else:
                    break

            # Eerst kijken of de pagina wegspringt (inlogcontrole). Dan heeft ook het zoeken naar
            # een cookiemelding geen zin; dat kostte bij het Leidsch Dagblad negen seconden.
            # Staat de lijst er in die eerste tellen al, dan is er ook geen cookiemelding nodig.
            gevonden = False
            opgegeven = False
            lijst_er_al = False
            if geef_op_bij:
                for _ in range(6):
                    if geef_op_bij in pagina.url:
                        opgegeven = True
                        break
                    if wait_selector and pagina.locator(wait_selector).count():
                        lijst_er_al = True
                        break
                    pagina.wait_for_timeout(500)

            if not opgegeven and not lijst_er_al:
                self._cookies(pagina, url, wait_selector)

            if opgegeven:
                pass
            elif wait_selector and geef_op_bij:
                # In stapjes wachten, zodat een sprong naar het verkeerde adres meteen opvalt
                for _ in range(SELECTOR_TIMEOUT_MS // 500):
                    if pagina.locator(wait_selector).count():
                        gevonden = True
                        break
                    if geef_op_bij in pagina.url:
                        opgegeven = True
                        break
                    pagina.wait_for_timeout(500)
                if not gevonden and not opgegeven:
                    print(f"  ⚠ '{wait_selector}' niet gevonden binnen "
                          f"{SELECTOR_TIMEOUT_MS // 1000}s, toch doorgaan")
            elif wait_selector:
                try:
                    pagina.wait_for_selector(wait_selector, state='attached',
                                             timeout=SELECTOR_TIMEOUT_MS)
                    gevonden = True
                except Exception:
                    print(f"  ⚠ '{wait_selector}' niet gevonden binnen "
                          f"{SELECTOR_TIMEOUT_MS // 1000}s, toch doorgaan")

            if opgegeven:
                pass
            elif gevonden and klaar_bij_selector:
                # De lijst kan in stukjes binnenkomen: wacht tot het aantal items niet meer groeit.
                vorig = -1
                for _ in range(8):
                    pagina.wait_for_timeout(400)
                    aantal = pagina.locator(wait_selector).count()
                    if aantal == vorig:
                        break
                    vorig = aantal
            else:
                try:
                    pagina.wait_for_load_state('networkidle', timeout=RUST_TIMEOUT_MS)
                except Exception:
                    pass
                pagina.wait_for_timeout(1000)

            html = pagina.content()
            self.laatste = {'url': url, 'eind_url': pagina.url, 'titel': pagina.title(), 'html': html}
            return BeautifulSoup(html, 'html.parser')
        finally:
            try:
                pagina.close()
            except Exception:
                pass


def haal_pagina_op(url, wait_until='domcontentloaded', wait_selector=None, klaar_bij_selector=False,
                   geef_op_bij=None):
    """Gebruikt de open browser van de ronde. Is er geen, dan opent hij er tijdelijk één,
    zodat je een losse scraper ook op zichzelf kunt testen."""
    if _actieve_sessie is not None:
        return _actieve_sessie.haal(url, wait_until, wait_selector, klaar_bij_selector, geef_op_bij)
    with BrowserSessie() as sessie:
        return sessie.haal(url, wait_until, wait_selector, klaar_bij_selector, geef_op_bij)


def vergeet_toestemming(url):
    if _actieve_sessie is not None:
        _actieve_sessie.vergeet_toestemming(url)


def laatste_pagina():
    """De laatst opgehaalde pagina (url, eind_url, titel, html), of None."""
    return _actieve_sessie.laatste if _actieve_sessie is not None else None
