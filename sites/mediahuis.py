"""De voorpagina van een regionale krant van Mediahuis (Leidsch Dagblad, Noordhollands Dagblad,
Leeuwarder Courant, Dagblad van het Noorden, De Limburger en de andere titels op hetzelfde
platform).

De voorpagina heeft twee genummerde lijsten met dezelfde opbouw: eerst 'Net binnen' (de nieuwste
verhalen) en daarna 'Meest gelezen'. De gemeentepagina's van deze kranten hebben geen lijst.
Nagekeken op leidschdagblad.nl, lc.nl, dvhn.nl, noordhollandsdagblad.nl en limburger.nl op
16 december 2026. Opgehaald worden het Leidsch Dagblad en sinds 23 december 2026 het Dagblad
van het Noorden, De Limburger en de stadssite Sikkom (zelfde platform, één lijst).
"""
from urllib.parse import urljoin

import licht
import netbinnen
from browser import haal_pagina_op, laatste_pagina
from cleaning import verwerk_titel, is_premium, haal_publicatie_tijd, haal_publisher_id, haal_sectie
from sites.lijst import NietBinnen

TOP = 10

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


def _lees(items, top, site_id, basis):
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
            url = urljoin(basis + '/', url)
        ruwe_titel = titel_el.get_text(strip=True)
        pub_id = haal_publisher_id(url, site_id)
        if pub_id and pub_id in gezien:
            continue
        if pub_id:
            gezien.add(pub_id)
        verhalen.append({
            'titel': verwerk_titel(ruwe_titel),
            'url': url,
            'uitgever': site_id,
            'publisher_id': pub_id,
            'premium': bool(article.select_one('[class*="teaser-premium"]')) or is_premium(ruwe_titel),
            'sectie': haal_sectie(url, site_id),
            'publicatie_tijd': haal_publicatie_tijd(ruwe_titel),
        })
    return verhalen


def maak_scraper(site_id, naam, url, top=TOP):
    """Maakt de scraper voor één titel. `url` is de voorpagina, zonder schuine streep aan het eind."""
    basis = url.rstrip('/')

    def scrape():
        print(f"  Ophalen {naam}...")
        # Eerst zonder browser: dat is snel. In een verse browser stuurt de site een bezoeker soms
        # eerst langs /auth/callback om te zien of hij is ingelogd, en dan komt de lijst niet
        # meteen. De scraper logt nergens in en leest alleen de openbare voorpagina.
        soup = licht.probeer(basis, lambda s: bool(s.select(RANG)))
        if soup is not None:
            print('  ✓ Zonder browser opgehaald')
        else:
            # In een verse browser springt de site eerst naar /auth/ en komt de lijst niet. Daar
            # tien seconden op wachten kostte elke ronde een halve minuut; nu stopt het wachten
            # zodra de sprong te zien is en volgt meteen de tweede poging, die wel de lijst geeft.
            soup = haal_pagina_op(basis, wait_selector=RANG, klaar_bij_selector=True, geef_op_bij='/auth/')
            pagina = laatste_pagina() or {}
            if not soup.select(RANG) and '/auth/' in pagina.get('eind_url', ''):
                print('  De site deed eerst een inlogcontrole; meteen nog een keer')
                soup = haal_pagina_op(basis, wait_selector=RANG, klaar_bij_selector=True)

        # De voorpagina heeft twee genummerde lijsten met dezelfde opbouw. Tot 16 december 2026
        # nam deze scraper de eerste tien regels, en dat was 'Net binnen' en niet 'Meest gelezen'.
        items = _lijst_onder(soup, 'meest gelezen')
        nieuw = _lijst_onder(soup, 'net binnen')
        # Een stadssite als Sikkom heeft maar één lijst. Staat 'Net binnen' daar alleen in het
        # menu, dan wijst dat kopje naar dezelfde lijst; die telt dan niet als net binnen.
        if nieuw and items and nieuw[0] is items[0]:
            nieuw = []
        netbinnen.onthoud(site_id, _lees(nieuw, netbinnen.MAX, site_id, basis))

        if not items:
            if soup.select(RANG):
                print("  ✗ Wel genummerde lijsten, maar geen met de kop 'Meest gelezen'")
                return []
            # Geen enkele genummerde lijst: dan is dit de voorpagina niet. De site zet er soms een
            # wachtpagina voor ("Even geduld..."). De krant heeft zijn lijst dan gewoon, wij kregen
            # hem alleen niet te zien. Leeg teruggeven zou op de site worden uitgelegd als "deze
            # krant toont zelf geen lijst", en dat klopt niet: het is een mislukte poging.
            print("  ✗ Geen teaser-rank items gevonden")
            titel = ' '.join(((laatste_pagina() or {}).get('titel') or '').split())[:80]
            raise NietBinnen('de voorpagina kwam niet door' + (f' (de site toonde: {titel})' if titel else ''))

        print(f"  ✓ {len(items)} items onder 'Meest gelezen'")

        artikelen = []
        for positie, verhaal in enumerate(_lees(items, top, site_id, basis), start=1):
            artikelen.append({
                'positie':         positie,
                'site_id':         site_id,
                'collectie_id':    f'{site_id}_meest_gelezen',
                'collectie_type':  'meest_gelezen',
                'scrape_url':      basis,
                **verhaal,
            })

        print(f"  ✓ {len(artikelen)} artikelen verwerkt")
        return artikelen

    return scrape
