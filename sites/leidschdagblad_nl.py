import licht
import netbinnen
from browser import haal_pagina_op, laatste_pagina
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd, haal_publisher_id, haal_sectie

SITE_ID    = 'leidschdagblad_nl'
NAAM       = 'Leidsch Dagblad'
SCRAPE_URL = 'https://www.leidschdagblad.nl'
TOP        = 10

RANG = 'li[data-testid^="teaser-rank-"]'


def _lijst_onder(soup, kop):
    """De genummerde lijst die bij een kopje hoort. De voorpagina heeft er twee met dezelfde
    opbouw: eerst 'Net binnen' (de nieuwste verhalen) en daarna 'Meest gelezen'. Het kopje staat
    ook in het menu; daarom telt de kleinste omhullende met een lijst, en dat is het blok zelf."""
    beste = []
    for el in soup.find_all(['span', 'h2', 'h3', 'h4']):
        if el.get_text(strip=True).lower() != kop:
            continue
        ouder = el
        for _ in range(8):
            ouder = ouder.parent
            if ouder is None:
                break
            items = ouder.select(RANG)
            if items:
                if not beste or len(items) < len(beste):
                    beste = items
                break
    return beste


def _lees(items, top):
    """Maakt van de lijstregels verhalen: kop, adres, premium en het nummer van de uitgever."""
    verhalen, gezien = [], set()
    for item in items[:top]:
        article = item.select_one('article')
        link = article.select_one('a[href]') if article else None
        titel_el = article.select_one('[class*="title-text"]') if article else None
        if not link or not titel_el:
            continue
        url = link.get('href', '')
        if not url.startswith('http'):
            url = f"https://www.leidschdagblad.nl{url}"
        ruwe_titel = titel_el.get_text(strip=True)
        pub_id = haal_publisher_id(url, SITE_ID)
        if pub_id and pub_id in gezien:
            continue
        if pub_id:
            gezien.add(pub_id)
        verhalen.append({
            'titel': verwerk_titel(ruwe_titel),
            'url': url,
            'uitgever': SITE_ID,
            'publisher_id': pub_id,
            'premium': bool(article.select_one('[class*="teaser-premium"]')) or is_premium(ruwe_titel),
            'sectie': haal_sectie(url, SITE_ID),
            'publicatie_tijd': haal_publicatie_tijd(ruwe_titel),
        })
    return verhalen


def scrape():
    print(f"  Ophalen {NAAM}...")
    # Eerst zonder browser: dat is snel. In een verse browser stuurt de site een bezoeker soms
    # eerst langs /auth/callback om te zien of hij is ingelogd, en dan komt de lijst niet meteen.
    # De scraper logt nergens in en leest alleen de openbare voorpagina.
    soup = licht.probeer(SCRAPE_URL, lambda s: bool(s.select(RANG)))
    if soup is not None:
        print('  ✓ Zonder browser opgehaald')
    else:
        # In een verse browser springt de site eerst naar /auth/ en komt de lijst niet. Daar tien
        # seconden op wachten kostte elke ronde een halve minuut; nu stopt het wachten zodra de
        # sprong te zien is en volgt meteen de tweede poging, die wel de lijst geeft.
        soup = haal_pagina_op(SCRAPE_URL, wait_selector=RANG, klaar_bij_selector=True, geef_op_bij='/auth/')
        pagina = laatste_pagina() or {}
        if not soup.select(RANG) and '/auth/' in pagina.get('eind_url', ''):
            print('  De site deed eerst een inlogcontrole; meteen nog een keer')
            soup = haal_pagina_op(SCRAPE_URL, wait_selector=RANG, klaar_bij_selector=True)

    # De voorpagina heeft twee genummerde lijsten met dezelfde opbouw. Tot 16 december 2026 nam
    # deze scraper de eerste tien regels, en dat was 'Net binnen' en niet 'Meest gelezen'.
    net_binnen = _lees(_lijst_onder(soup, 'net binnen'), netbinnen.MAX)
    netbinnen.onthoud(SITE_ID, net_binnen)

    items = _lijst_onder(soup, 'meest gelezen')
    if not items:
        if soup.select(RANG):
            print("  ✗ Wel genummerde lijsten, maar geen met de kop 'Meest gelezen'")
        else:
            print("  ✗ Geen teaser-rank items gevonden")
        return []

    print(f"  ✓ {len(items)} items onder 'Meest gelezen'")

    artikelen = []
    for positie, verhaal in enumerate(_lees(items, TOP), start=1):
        artikelen.append({
            'positie':         positie,
            'site_id':         SITE_ID,
            'collectie_id':    f'{SITE_ID}_meest_gelezen',
            'collectie_type':  'meest_gelezen',
            'scrape_url':      SCRAPE_URL,
            **verhaal,
        })

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
