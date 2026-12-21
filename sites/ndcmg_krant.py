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
        # Eerste ol.list-rest = desktop-widget (DVHN heeft ook mobiele versie).
        lijst = soup.select_one('ol.list-rest')
        if not lijst:
            headings = [
                h.get_text(strip=True) for h in soup.find_all(['h2', 'h3'])
                if 'meest' in h.get_text().lower()
            ][:4]
            raise ValueError(
                f"[{naam}] 'ol.list-rest' niet gevonden op {scrape_url}\n"
                f"  'Meest'-headings op pagina: {headings or '(geen)'}\n"
                f"  → Controleer of de sidebar-widget aanwezig is of de class is gewijzigd."
            )

        # ── Items zoeken ─────────────────────────────────────────────────
        # omr-border is de stabiele klasse; is-full veranderde naar is-full-tablet/is-half-desktop
        items = lijst.select('li.column.omr-border')
        if not items:
            raise ValueError(
                f"[{naam}] Geen 'li.column.omr-border' in ol.list-rest op {scrape_url}\n"
                f"  Lijst-HTML (eerste 300 tekens): {str(lijst)[:300]!r}\n"
                f"  → Controleer of de li-klasse is gewijzigd."
            )

        print(f"  ✓ {len(items)} items gevonden")

        # ── Artikelen verwerken ──────────────────────────────────────────
        artikelen   = []
        geziene_ids = set()

        for positie, item in enumerate(items[:TOP], start=1):
            link = item.select_one('article a')
            if not link:
                print(f"  ⚠ Item {positie}: geen link — overgeslagen")
                continue

            href = link.get('href', '')
            artikel_url = href if href.startswith('http') else basis_url.rstrip('/') + href

            titel_el = item.select_one('h2.title')
            if not titel_el:
                print(f"  ⚠ Item {positie}: geen 'h2.title' (url: {artikel_url}) — overgeslagen")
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
