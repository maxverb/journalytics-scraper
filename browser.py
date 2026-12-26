"""Eén gedeelde browser voor de hele scrape-ronde.

Vroeger startte elke pagina een eigen browser en wachtte tot 18 seconden op cookieknoppen.
Nu blijft één browser open: cookietoestemming hoeft per domein maar één keer, afbeeldingen,
video en lettertypen worden niet geladen, en een pagina is klaar zodra de lijst er staat.

Staat de lijst al in de HTML die de server stuurt (het AD), dan haalt de browser van een
volgende pagina van dezelfde site alleen die HTML op: zie BrowserSessie.kaal.

`python browser.py` start de browser één keer en zegt of dat lukt; de workflow gebruikt dat
om te zien of er nog pakketten geïnstalleerd moeten worden.
"""
import os
import platform
import threading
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

# Zo heet een pagina die een site voor de echte pagina zet. Staat er niets op de pagina en heet hij
# zo, dan is de uitkomst "niet binnengekomen" en niet "deze site toont geen lijst".
WACHTPAGINA = ('even geduld', 'een ogenblik', 'just a moment', 'checking your browser', 'attention required',
               'access denied', 'toegang geweigerd', 'are you a robot', 'ben je een robot', 'captcha')


def is_wachtpagina(titel):
    titel = ' '.join((titel or '').lower().split())
    return any(woord in titel for woord in WACHTPAGINA)


_CF_MARKERS = ('Beveiliging wordt geverifieerd', 'Just a moment', 'Checking your browser')
_ZWARE_BRONNEN = {'image', 'media', 'font'}

# De browser zegt eerlijk wie hij is: het besturingssysteem waar hij op draait, de versie van
# Chromium die echt draait, en de naam van de scraper erachter. Er wordt niets verborgen: de
# browser meldt zelf aan de site dat hij geautomatiseerd is (navigator.webdriver). Weigert een
# site hem daarom, dan staat die bron op het statusscherm als mislukt. Omzeilen doet de scraper niet.
_SYSTEMEN = {
    'Linux': 'X11; Linux x86_64',
    'Darwin': 'Macintosh; Intel Mac OS X 10_15_7',
    'Windows': 'Windows NT 10.0; Win64; x64',
}
_USER_AGENT = (
    'Mozilla/5.0 ({systeem}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{versie} Safari/537.36 '
    'Journalytics/1.0 (redactiemonitor regionale omroepen)'
)

LAAD_TIMEOUT_MS = int(os.environ.get('JL_LAAD_TIMEOUT_MS', '25000'))
RUST_TIMEOUT_MS = int(os.environ.get('JL_RUST_TIMEOUT_MS', '8000'))
SELECTOR_TIMEOUT_MS = int(os.environ.get('JL_SELECTOR_TIMEOUT_MS', '10000'))
# Na de klik op een cookieknop: even de tijd voor een herlaadbeurt om te beginnen
NA_KLIK_MS = int(os.environ.get('JL_NA_KLIK_MS', '500'))
# Alleen de HTML ophalen (kaal): hoe lang dat mag duren, en de rust tussen twee aanvragen aan
# dezelfde site. Met die rust gaat het nog altijd rustiger dan een gewone bezoeker die klikt.
KAAL_TIMEOUT_MS = int(os.environ.get('JL_KAAL_TIMEOUT_MS', '8000'))
KAAL_PAUZE = float(os.environ.get('JL_KAAL_PAUZE', '0.5'))
# Zo lang krijgt een wachtpagina ("Even geduld...") de tijd om vanzelf door te gaan. Kwam een krant
# van Mediahuis door, dan was dat in de logboeken van 23 tot en met 25 december 2026 binnen vier
# seconden; langer wachten (tot 26 december 38 seconden per poging) leverde nooit iets op.
WACHTPAGINA_MS = int(os.environ.get('JL_WACHTPAGINA_MS', '6000'))

# De open browser van de ronde. Per draad een eigen: Playwright laat zich niet over draden
# verdelen (zie tegelijk.py).
_draad = threading.local()


def _sessie():
    return getattr(_draad, 'sessie', None)


def _domein(url):
    """'https://www.ad.nl/delft' → 'ad.nl' (genoeg om cookietoestemming per site te onthouden)."""
    host = (urlparse(url).hostname or '').lower()
    delen = host.split('.')
    return '.'.join(delen[-2:]) if len(delen) >= 2 else host


class BrowserSessie:
    """Houdt één browser en één browsercontext open voor alle pagina's van een ronde (of van één
    draad van de ronde). Met lui=True start de browser pas bij de eerste pagina die hem nodig heeft."""

    def __init__(self, lui=False):
        self._lui = lui
        self._pw = None
        self._browser = None
        self._context = None
        # per domein: 'ja' = toestemming gegeven, 'nee' = nog geen cookiemelding gezien
        self._toestemming = {}
        # de laatst opgehaalde pagina, om te kunnen bewaren als een bron niets oplevert
        self.laatste = None
        # Alleen de HTML ophalen (kaal): op welke sites deze ronde al een volledige pagina is
        # geladen, waar het kaal niet bleek te werken, en wanneer een site voor het laatst is
        # aangesproken (voor de rust tussen twee aanvragen).
        self._bezocht = set()
        self._zoek_knop = set()     # sites waar na een mislukte poging altijd naar de cookieknop wordt gezocht
        self._kaal_geen_zin = set()
        self._kaal_missers = {}
        self._laatst = {}

    def __enter__(self):
        if not self._lui:
            self._start()
        _draad.sessie = self
        return self

    def _start(self):
        """Start de browser, als dat nog niet gebeurd is."""
        if self._context is not None:
            return
        self._sluit()               # wat er van een eerdere, mislukte start nog openstaat
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        opties = {'headless': True}
        # Alleen voor lokaal testen: een al geïnstalleerde Chrome gebruiken.
        if os.environ.get('JL_CHROME_PAD'):
            opties['executable_path'] = os.environ['JL_CHROME_PAD']
        self._browser = self._pw.chromium.launch(**opties)
        context = self._browser.new_context(
            user_agent=_USER_AGENT.format(
                systeem=_SYSTEMEN.get(platform.system(), _SYSTEMEN['Linux']),
                versie=self._browser.version or '0.0.0.0'),
            locale='nl-NL',
            timezone_id='Europe/Amsterdam',
            viewport={'width': 1280, 'height': 800},
        )
        context.route('**/*', self._filter)
        self._context = context

    def __exit__(self, *exc):
        _draad.sessie = None
        self._sluit()
        return False

    def _sluit(self):
        for sluit in (
            lambda: self._context and self._context.close(),
            lambda: self._browser and self._browser.close(),
            lambda: self._pw and self._pw.stop(),
        ):
            try:
                sluit()
            except Exception:
                pass
        self._context = self._browser = self._pw = None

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
        self._zoek_knop.add(_domein(url))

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
            # Een site die we deze ronde nog niet zagen. Staat de lijst er al, dan is er geen
            # toestemming nodig om hem te lezen en hoeft er niet naar een knop gezocht te worden.
            # Bij een tweede poging (vergeet_toestemming) zoeken we wel, voor de zekerheid.
            try:
                if (wait_selector and domein not in self._zoek_knop
                        and pagina.locator(wait_selector).count()):
                    return
            except Exception:
                pass

        einde = time.monotonic() + budget
        while True:
            for selector in COOKIE_SELECTORS:
                try:
                    knop = pagina.locator(selector).first
                    if knop.is_visible():
                        knop.click(timeout=3000)
                        print(f"  ✓ Cookie: {selector}")
                        self._na_klik(pagina, wait_selector)
                        self._toestemming[domein] = 'ja'
                        return
                except Exception:
                    continue
            if time.monotonic() >= einde:
                break
            pagina.wait_for_timeout(300)
        self._toestemming[domein] = 'nee'

    @staticmethod
    def _na_klik(pagina, wait_selector):
        """Na de klik op een cookieknop. Wachten tot het netwerk stil is duurt op een site met
        advertenties de volle acht seconden, elke ronde opnieuw. Weten we welke lijst we zoeken,
        dan wacht haal() daar zelf op; hier is dan alleen nodig dat een herlaadbeurt, als de
        site die doet, begonnen en weer leesbaar is."""
        if not wait_selector:
            try:
                pagina.wait_for_load_state('networkidle', timeout=RUST_TIMEOUT_MS)
            except Exception:
                pass
            return
        pagina.wait_for_timeout(NA_KLIK_MS)
        try:
            pagina.wait_for_load_state('domcontentloaded', timeout=RUST_TIMEOUT_MS)
        except Exception:
            pass

    def _rust(self, domein):
        """Houdt KAAL_PAUZE seconden tussen twee aanvragen aan dezelfde site."""
        wacht = KAAL_PAUZE - (time.monotonic() - self._laatst.get(domein, 0))
        if wacht > 0:
            time.sleep(wacht)

    def kaal_heeft_geen_zin(self, url, zeker=True):
        """Voor de rest van de ronde gaat deze site weer met volledige pagina's. Met zeker=False
        pas bij de tweede melding: één rare pagina (een storing bij één gemeente) zegt nog niets
        over de rest van de site."""
        domein = _domein(url)
        self._kaal_missers[domein] = self._kaal_missers.get(domein, 0) + 1
        if zeker or self._kaal_missers[domein] >= 2:
            self._kaal_geen_zin.add(domein)

    def kaal(self, url):
        """Haalt alleen de HTML van een pagina op: een gewoon paginabezoek van deze browser,
        maar zonder alles wat de pagina daarna nog laadt (scripts, stijlen, advertenties).

        Kan alleen op een site waar deze ronde al een volledige pagina is geladen, zodat de
        cookiemelding is afgehandeld. Geeft BeautifulSoup terug, of None als het zo niet gaat
        (nog geen volledige pagina, een weigering, een sprong naar een andere site); de aanroeper
        laadt de pagina dan op de gewone manier. Na een weigering wordt het voor die site deze
        ronde niet opnieuw geprobeerd.
        """
        domein = _domein(url)
        if domein not in self._bezocht or domein in self._kaal_geen_zin:
            return None
        self._rust(domein)
        self._start()
        pagina = self._context.new_page()
        try:
            def alleen_het_document(route):
                try:
                    verzoek = route.request
                    if verzoek.is_navigation_request() and verzoek.frame == pagina.main_frame:
                        route.fallback()        # verder langs de regel van de hele browser (_filter)
                    else:
                        route.abort()
                except Exception:
                    pass
            # Een regel op de pagina gaat voor de regel van de hele browser
            pagina.route('**/*', alleen_het_document)
            antwoord = pagina.goto(url, wait_until='commit', timeout=KAAL_TIMEOUT_MS)
            if antwoord is None or antwoord.status != 200 or _domein(antwoord.url) != domein:
                wat = 'geen antwoord' if antwoord is None else f'code {antwoord.status} op {antwoord.url}'
                print(f'  Alleen de HTML ophalen lukt bij {domein} niet ({wat}); verder met volledige pagina\'s')
                self._kaal_geen_zin.add(domein)
                return None
            html = antwoord.text()
            self.laatste = {'url': url, 'eind_url': antwoord.url, 'titel': '', 'html': html}
            soup = BeautifulSoup(html, 'html.parser')
            if soup.title:
                self.laatste['titel'] = soup.title.get_text(strip=True)
            return soup
        except Exception as e:
            print(f'  Alleen de HTML ophalen lukt bij {domein} niet ({type(e).__name__}); '
                  'verder met volledige pagina\'s')
            self._kaal_geen_zin.add(domein)
            return None
        finally:
            self._laatst[domein] = time.monotonic()
            try:
                pagina.close()
            except Exception:
                pass

    def haal(self, url, wait_until='domcontentloaded', wait_selector=None, klaar_bij_selector=False,
             geef_op_bij=None):
        """Haalt een pagina op en geeft de HTML terug als BeautifulSoup.

        wait_selector       wacht tot dit element er staat (de lijst die we willen lezen)
        klaar_bij_selector  True: zodra het element er staat is de pagina klaar. Alleen
                            gebruiken als de lijst in één keer op de pagina komt.
        geef_op_bij         stuk van een adres. Springt de pagina daarheen (bijvoorbeeld '/auth/'
                            bij een inlogcontrole), dan komt de lijst niet meer en heeft wachten
                            geen zin: de pagina wordt meteen teruggegeven zoals hij is.

        Staat er een wachtpagina voor en gaat die niet vanzelf door, dan komt die pagina terug
        zoals hij is. De scraper doet er niets aan om er langs te komen.
        """
        self._start()
        pagina = self._context.new_page()
        try:
            pagina.goto(url, wait_until=wait_until, timeout=LAAD_TIMEOUT_MS)

            if self._blijft_wachtpagina(pagina, wait_selector):
                print(f'  De site houdt een wachtpagina voor ({WACHTPAGINA_MS / 1000:.0f}s gewacht); gestopt')
                html = self._inhoud(pagina)
                self.laatste = {'url': url, 'eind_url': pagina.url, 'titel': pagina.title(), 'html': html}
                return BeautifulSoup(html, 'html.parser')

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
                # Laadt de site zich na de cookieklik opnieuw, dan is de lijst even weg: een lege
                # stand telt daarom niet als klaar.
                vorig = -1
                for _ in range(10):
                    pagina.wait_for_timeout(400)
                    try:
                        aantal = pagina.locator(wait_selector).count()
                    except Exception:
                        aantal = -2
                    if aantal == vorig and aantal > 0:
                        break
                    vorig = aantal
            else:
                try:
                    pagina.wait_for_load_state('networkidle', timeout=RUST_TIMEOUT_MS)
                except Exception:
                    pass
                pagina.wait_for_timeout(1000)

            html = self._inhoud(pagina)
            self.laatste = {'url': url, 'eind_url': pagina.url, 'titel': pagina.title(), 'html': html}
            if _domein(pagina.url) == _domein(url):
                self._bezocht.add(_domein(url))
            return BeautifulSoup(html, 'html.parser')
        finally:
            self._laatst[_domein(url)] = time.monotonic()
            try:
                pagina.close()
            except Exception:
                pass

    @staticmethod
    def _blijft_wachtpagina(pagina, wait_selector=None):
        """Wacht WACHTPAGINA_MS tot een wachtpagina of een controle vanzelf doorgaat naar de echte
        pagina. Geeft True terug als de wachtpagina dan nog in beeld is."""
        einde = time.monotonic() + WACHTPAGINA_MS / 1000
        while True:
            try:
                if wait_selector and pagina.locator(wait_selector).count():
                    return False
                in_titel = is_wachtpagina(pagina.title())
                if not in_titel and not any(m in pagina.content() for m in _CF_MARKERS):
                    return False
            except Exception:       # de pagina wisselt net, misschien naar de echte
                in_titel = False
            if time.monotonic() >= einde:
                return in_titel
            pagina.wait_for_timeout(500)

    @staticmethod
    def _inhoud(pagina):
        """De HTML van de pagina. Is de pagina net aan het wisselen, dan even opnieuw."""
        for poging in range(3):
            try:
                return pagina.content()
            except Exception:
                if poging == 2:
                    raise
                pagina.wait_for_timeout(500)


def haal_pagina_op(url, wait_until='domcontentloaded', wait_selector=None, klaar_bij_selector=False,
                   geef_op_bij=None):
    """Gebruikt de open browser van de ronde. Is er geen, dan opent hij er tijdelijk één,
    zodat je een losse scraper ook op zichzelf kunt testen."""
    if _sessie() is not None:
        return _sessie().haal(url, wait_until, wait_selector, klaar_bij_selector, geef_op_bij)
    with BrowserSessie() as sessie:
        return sessie.haal(url, wait_until, wait_selector, klaar_bij_selector, geef_op_bij)


def haal_kaal(url):
    """Alleen de HTML van een pagina, via de open browser van de ronde (zie BrowserSessie.kaal).
    Geeft None als dat niet kan; laad de pagina dan met haal_pagina_op."""
    return _sessie().kaal(url) if _sessie() is not None else None


def kaal_heeft_geen_zin(url, zeker=True):
    if _sessie() is not None:
        _sessie().kaal_heeft_geen_zin(url, zeker)


def vergeet_toestemming(url):
    if _sessie() is not None:
        _sessie().vergeet_toestemming(url)


def laatste_pagina():
    """De laatst opgehaalde pagina (url, eind_url, titel, html), of None."""
    return _sessie().laatste if _sessie() is not None else None


def _proef():
    """Start de browser één keer en leest een pagina van één regel. Gebruikt door de workflow."""
    try:
        with BrowserSessie() as sessie:
            pagina = sessie._context.new_page()
            pagina.set_content('<p id="ok">werkt</p>')
            tekst = pagina.inner_text('#ok')
            versie = sessie._browser.version
        if tekst != 'werkt':
            raise RuntimeError('de proefpagina kwam niet door')
    except Exception as e:
        print(f'De browser start niet: {type(e).__name__}: {str(e).splitlines()[0][:300]}')
        return 1
    print(f'De browser start (Chromium {versie}).')
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(_proef())
