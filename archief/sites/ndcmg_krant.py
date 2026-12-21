"""Factory voor NDC Mediagroep-kranten met Vue/Bulma frontend.

Bekende sites: dvhn.nl (Dagblad van het Noorden), frieschdagblad.nl
Structuur: o-teaser / o-mostread componenten; ol.list-rest met li.column.omr-border.
DVHN heeft zowel een desktop- als mobiele widget; we pakken de eerste ol.list-rest
(desktop, meeste items). Artikelen zijn niet als premium gemarkeerd in de widget.
"""
import re
from browser import haal_pagina_op
from cleaning import verwerk_titel, haal_sectie

TOP = 5

_ID_RE = re.compile(r'(\d+)\.html$')


def _haal_publisher_id(url: str) -> str | None:
    m = _ID_RE.search(url)
    return m.group(1) if m else None


def maak_scraper(site_id: str, naam: str, basis_url: str):
    """Geeft een scrape()-functie terug voor een NDC Mediagroep-krant.

    Args:
        site_id:   unieke identifier, bv. 'dvhn_nl'
        naam:      leesbare naam, bv. 'Dagblad van het Noorden'
        basis_url: domein incl. protocol, bv. 'https://www.dvhn.nl'
    """
    scrape_url = basis_url

    def scrape():
        print(f"  Ophalen {naam} ({scrape_url})...")
        soup = haal_pagina_op(scrape_url)

        # ── Widget zoeken ────────────────────────────────────────────────
        # Primair: ol.list-rest = desktop-widget (DVHN heeft ook mobiele versie)
        # Fallback 1: [class*="o-mostread"] container
        # Fallback 2: heading-gebaseerd — zoek container met "meest gelezen" tekst
        lijst = soup.select_one('ol.list-rest')
        if not lijst:
            lijst = soup.select_one('[class*="o-mostread"] ol, [class*="o-mostread"] ul')
        if not lijst:
            # Zoek de container op basis van heading-tekst
            for el in soup.find_all(['section', 'aside', 'div', 'nav']):
                h = el.find(lambda t: t.name in ('h2', 'h3', 'h4', 'span')
                            and 'meest gelezen' in t.get_text(strip=True).lower())
                if h:
                    ol = el.find(['ol', 'ul'])
                    if ol:
                        lijst = ol
                        break

        if not lijst:
            headings = [
                h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])
                if 'meest' in h.get_text().lower()
            ][:4]
            raise ValueError(
                f"[{naam}] Geen meest-gelezen widget gevonden op {scrape_url}\n"
                f"  Geprobeerd: ol.list-rest, o-mostread, heading-gebaseerd\n"
                f"  'Meest'-headings op pagina: {headings or '(geen)'}\n"
                f"  → Controleer of de sidebar-widget aanwezig is of de class is gewijzigd."
            )

        # ── Items zoeken ─────────────────────────────────────────────────
        # Primair: li.column.omr-border
        # Fallback: alle li's in de widget
        items = lijst.select('li.column.omr-border')
        if not items:
            items = lijst.select('li')
        if not items:
            raise ValueError(
                f"[{naam}] Geen li-items gevonden in de widget op {scrape_url}\n"
                f"  Widget-HTML (eerste 300 tekens): {str(lijst)[:300]!r}\n"
                f"  → Controleer of de li-klasse is gewijzigd."
            )

        print(f"  ✓ {len(items)} items gevonden")

        # ── Artikelen verwerken ──────────────────────────────────────────
        artikelen   = []
        geziene_ids = set()

        for positie, item in enumerate(items[:TOP], start=1):
            link = (
                item.select_one('article a')
                or item.select_one('a[href]')
            )
            if not link:
                print(f"  ⚠ Item {positie}: geen link — overgeslagen")
                continue

            href = link.get('href', '')
            artikel_url = href if href.startswith('http') else basis_url.rstrip('/') + href

            titel_el = (
                item.select_one('h2.title')
                or item.select_one('h2, h3')
                or item.select_one('[class*="title"], [class*="heading"]')
            )
            if not titel_el:
                print(f"  ⚠ Item {positie}: geen titel (url: {artikel_url}) — overgeslagen")
                continue

            ruwe_titel = titel_el.get_text(strip=True)
            if not ruwe_titel:
                print(f"  ⚠ Item {positie}: lege titel — overgeslagen")
                continue

            pub_id = _haal_publisher_id(artikel_url)
            if not pub_id:
                print(f"  ⚠ Item {positie}: geen numeriek ID in '{artikel_url}'")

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
                'premium':        False,  # widget verbergt premium-indicatoren (hide-premium class)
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
