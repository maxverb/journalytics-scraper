"""Factory voor Mediahuis-kranten met CSS-modules React frontend.

Bekende sites: limburger.nl, noordhollandsdagblad.nl, haarlemsdagblad.nl, gooieneemlander.nl
Structuur: BrandedHeading + ListTeaser componenten met hash-suffix klassen.
Items hebben doorgaans data-testid="teaser-rank-N"; als die ontbreekt wordt gevallen
terug op li's met een list-teaser__link element (bijv. haarlemsdagblad).
"""
import re
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

TOP = 5

_ID_RE = re.compile(r'(\d+)\.html$')


def _haal_publisher_id(artikel_el, url: str) -> str | None:
    # Voorkeur: data-article-id attribuut op article element
    if artikel_el:
        aid = artikel_el.get('data-article-id')
        if aid:
            return aid
    # Fallback: numeriek ID voor .html
    m = _ID_RE.search(url)
    return m.group(1) if m else None


def maak_scraper(site_id: str, naam: str, basis_url: str):
    """Geeft een scrape()-functie terug voor een Mediahuis-krant.

    Args:
        site_id:   unieke identifier, bv. 'limburger_nl'
        naam:      leesbare naam, bv. 'De Limburger'
        basis_url: domein incl. protocol, bv. 'https://www.limburger.nl'
    """
    scrape_url = basis_url

    def scrape():
        print(f"  Ophalen {naam} ({scrape_url})...")
        soup = haal_pagina_op(scrape_url, wait_selector='li[data-testid^="teaser-rank-"]')

        # ── Widget zoeken ────────────────────────────────────────────────
        # Klassen zijn CSS-modules met hash-suffix, bv. branded-heading__inner__CCOOI
        # → zoek span[class*="branded-heading__inner"] met tekst "meest gelezen"
        heading_span = next(
            (s for s in soup.select('[class*="branded-heading__inner"]')
             if 'meest gelezen' in s.get_text(strip=True).lower()),
            None,
        )
        if not heading_span:
            headings = [h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])][:6]
            raise ValueError(
                f"[{naam}] 'Meest gelezen' heading niet gevonden op {scrape_url}\n"
                f"  H2/H3 headings: {headings or '(geen)'}\n"
                f"  → Controleer of de branded-heading klasse of widgettekst is gewijzigd."
            )

        # Stap omhoog naar de teaserListContainer-div die ook de ol bevat
        container = heading_span.find_parent(
            'div', class_=lambda c: c and any('teaserListContainer' in cls for cls in c)
        )
        if not container:
            # Fallback: twee niveaus boven de h2
            container = heading_span.find_parent('h2') and heading_span.find_parent('h2').find_parent('div')
            container = heading_span.find_parent('div').find_parent('div') if not container else container

        # ── Items zoeken ─────────────────────────────────────────────────
        # Primair: li[data-testid="teaser-rank-N"] — aanwezig op nhd/limburger/gooi
        # Fallback 1: li's met een list-teaser__link klasse (fragment)
        # Fallback 2: li's met een teaser__link of teaser-link klasse (hernoemde variant)
        # Fallback 3: breed — elke li in de widget met een artikel-link
        zoek_in = container if container else soup
        items = zoek_in.select('li[data-testid^="teaser-rank-"]')
        if not items:
            items = [
                li for li in zoek_in.select('li')
                if li.select_one('[class*="list-teaser__link"]')
            ]
        if not items:
            items = [
                li for li in zoek_in.select('li')
                if li.select_one('[class*="teaser__link"], [class*="teaser-link"]')
            ]
        if not items:
            # Brede fallback: elke li met een a-tag die naar een artikel linkt
            items = [
                li for li in zoek_in.select('li')
                if li.find('a', href=lambda h: h and (
                    '.html' in h or '/artikel/' in h or '/nieuws/' in h
                ))
            ]

        if not items:
            raise ValueError(
                f"[{naam}] Geen meest-gelezen items gevonden op {scrape_url}\n"
                f"  Geprobeerd: data-testid, list-teaser__link, teaser__link, artikel-links\n"
                f"  → Controleer of de widget-structuur is gewijzigd."
            )

        print(f"  ✓ {len(items)} items gevonden")

        # ── Artikelen verwerken ──────────────────────────────────────────
        artikelen   = []
        geziene_ids = set()

        for positie, item in enumerate(items[:TOP], start=1):
            link = (
                item.select_one('[class*="list-teaser__link"]')
                or item.select_one('[class*="teaser__link"]')
                or item.select_one('[class*="teaser-link"]')
                or item.find('a', href=lambda h: h and (
                    '.html' in h or '/artikel/' in h or '/nieuws/' in h
                ))
            )
            if not link:
                print(f"  ⚠ Item {positie}: geen link — overgeslagen")
                continue

            href = link.get('href', '')
            artikel_url = href if href.startswith('http') else basis_url.rstrip('/') + '/' + href.lstrip('/')

            titel_el = (
                item.select_one('[class*="list-teaser__title-text"]')
                or item.select_one('[class*="teaser__title"]')
                or item.select_one('[class*="teaser-title"]')
                or item.find(['h2', 'h3', 'h4', 'span'], string=lambda t: t and len(t.strip()) > 5)
            )
            if not titel_el:
                print(f"  ⚠ Item {positie}: geen titel (url: {artikel_url}) — overgeslagen")
                continue

            ruwe_titel = titel_el.get_text(strip=True)
            if not ruwe_titel:
                print(f"  ⚠ Item {positie}: lege titel — overgeslagen")
                continue

            artikel_el = item.find('article')
            pub_id     = _haal_publisher_id(artikel_el, artikel_url)
            # Premium: visually-hidden span met tekst "Premium" → aanwezig voor premium-artikelen
            premium    = bool(item.find('span', string='Premium'))

            if pub_id and pub_id in geziene_ids:
                print(f"  ⚠ Item {positie}: duplicaat pub_id '{pub_id}' — overgeslagen")
                continue
            if pub_id:
                geziene_ids.add(pub_id)

            artikelen.append({
                'positie':        positie,
                'titel':          verwerk_titel(ruwe_titel),
                'url':            artikel_url,
                'site_id':        site_id,
                'uitgever':       site_id,
                'collectie_id':   f'{site_id}_meest_gelezen',
                'collectie_type': 'meest_gelezen',
                'scrape_url':     scrape_url,
                'premium':        premium,
                'publisher_id':   pub_id,
                'sectie':         haal_sectie(artikel_url, site_id),
            })

        if not artikelen:
            raise ValueError(
                f"[{naam}] 0 artikelen verwerkt uit {len(items)} items op {scrape_url}\n"
                f"  Zie de ⚠-waarschuwingen hierboven voor de oorzaak per item."
            )

        print(f"  ✓ {len(artikelen)} artikelen verwerkt")
        return artikelen

    return scrape
