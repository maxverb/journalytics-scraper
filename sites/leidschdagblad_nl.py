import licht
from browser import haal_pagina_op, laatste_pagina
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd, haal_publisher_id, haal_sectie

SITE_ID    = 'leidschdagblad_nl'
NAAM       = 'Leidsch Dagblad'
SCRAPE_URL = 'https://www.leidschdagblad.nl'
TOP        = 10

def scrape():
    print(f"  Ophalen {NAAM}...")
    # Eerst zonder browser: dat is snel en omzeilt de inlogcontrole die de site in een browser
    # soms eerst doet (de pagina springt dan naar /auth/callback en de lijst komt niet).
    RANG = 'li[data-testid^="teaser-rank-"]'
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

    # Items zijn li-elementen met data-testid="teaser-rank-N"
    items = soup.select(RANG)
    if not items:
        print("  ✗ Geen teaser-rank items gevonden")
        return []

    print(f"  ✓ {len(items)} items gevonden")

    artikelen = []
    geziene_ids = set()

    for positie, item in enumerate(items[:TOP], start=1):
        article = item.select_one('article')
        if not article:
            continue

        link = article.select_one('a[href]')
        if not link:
            continue
        url = link.get('href', '')
        if not url.startswith('http'):
            url = f"https://www.leidschdagblad.nl{url}"

        # Titel: span met "title-text" in class
        titel_el = article.select_one('[class*="title-text"]')
        if not titel_el:
            continue
        ruwe_titel = titel_el.get_text(strip=True)

        # Premium: aanwezig als TeaserPremium div bestaat
        premium = bool(article.select_one('[class*="teaser-premium"]')) or is_premium(ruwe_titel)

        pub_id = haal_publisher_id(url, SITE_ID)
        sectie = haal_sectie(url, SITE_ID)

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
            'premium':         premium,
            'publicatie_tijd': haal_publicatie_tijd(ruwe_titel),
            'publisher_id':    pub_id,
            'sectie':          sectie,
        })

    print(f"  ✓ {len(artikelen)} artikelen verwerkt")
    return artikelen
