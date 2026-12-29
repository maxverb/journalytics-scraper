"""Eén scraper voor alle lokale sites: de pagina ophalen, het blok met de lijst vinden,
en er nette artikelen van maken.

Per platform staat in sites/platforms.py een kleine functie die in een pagina het blok zoekt
en per item (adres, kop) teruggeeft. Dit bestand doet de rest: eerst zonder browser proberen
en zo nodig met, adressen heel maken, ontdubbelen en nummeren.

Wat een vind-functie teruggeeft:
  None        het blok staat niet op de pagina (waarschijnlijk is de site veranderd): fout
  []          het blok staat er, maar is leeg: geen lijst, geen storing
  [(href, kop), ...]
"""
import re
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit

import licht
from browser import haal_pagina_op, is_wachtpagina
from cleaning import verwerk_titel

TOP = 10


class GeenLijst(Exception):
    """De pagina is goed opgehaald, maar er staat (nu) geen meest-gelezen-lijst op.
    Dat is een geldige uitkomst en geen storing: de ronde probeert het niet opnieuw."""


class NietBinnen(Exception):
    """De site liet de pagina zelf niet zien: er stond een wachtpagina of een controle voor. De
    krant heeft zijn lijst dan gewoon, wij kregen hem alleen niet te lezen. Dat is een mislukte
    poging en geen "geen lijst". De scraper omzeilt zo'n pagina niet; een volgende ronde probeert
    het opnieuw."""


def net_adres(pagina_url, href, zoekdeel=None):
    """Maakt van een (relatief) adres een heel adres zonder zoekdeel, met spaties en
    leestekens gecodeerd. '/Rotterdam & Regio/brand' wordt '/Rotterdam%20%26%20Regio/brand'.
    `zoekdeel` is het ene stukje van het zoekdeel dat blijft staan, voor een site die het
    artikelnummer daar heeft: met 'id' wordt '/article.php?id=12&slug=brand' '/article.php?id=12'.
    Ontbreekt het, dan is het geen artikel en komt er None terug."""
    delen = urlsplit(urljoin(pagina_url, href.strip()))
    if delen.scheme not in ('http', 'https'):
        return None
    pad = quote(unquote(delen.path), safe='/~')
    zoek = ''
    if zoekdeel:
        waarde = parse_qs(delen.query).get(zoekdeel)
        if not waarde:
            return None
        zoek = urlencode({zoekdeel: waarde[0]})
    return urlunsplit((delen.scheme, delen.netloc, pad, zoek, ''))


def _kop(tekst):
    tekst = ' '.join((tekst or '').split())
    if tekst.endswith('..') and not tekst.endswith('...'):
        tekst = tekst[:-2].rstrip() + '…'       # de site kapt lange koppen zelf af
    return verwerk_titel(tekst)


def _koppen_op(soup):
    return [' '.join(h.get_text(' ', strip=True).split())[:50]
            for h in soup.find_all(['h1', 'h2', 'h3', 'h4'])][:8]


def maak_scraper(site_id, naam, url, vind, *, uitgever=None, id_patroon=None, sectie=None,
                 met_browser=False, wacht_op=None, via_artikel=None, te_oud=None, na_lezen=None,
                 zoekdeel=None):
    """Geeft een scrape()-functie terug.

    vind         functie(soup) die het blok leest, zie boven
    uitgever     sleutel waaronder artikelen ontdubbeld worden; standaard de site zelf.
                 Sites die hun artikelnummers delen (alle Rodi-edities) krijgen dezelfde.
    id_patroon   regex met één groep die het artikelnummer uit het pad haalt;
                 zonder patroon is het laatste stuk van het pad de sleutel
    sectie       functie(padstukken) die de rubriek geeft, of None
    met_browser  True: de lijst komt er pas door JavaScript bij, dus meteen de browser
    wacht_op     css-selector van een item, voor de browser
    via_artikel  functie(soup) die adressen van artikelen op de startpagina geeft (een lijst, of
                 een enkel adres), voor sites waar de lijst alleen op artikelpagina's staat.
                 Ze worden om de beurt geprobeerd tot er een de lijst heeft
    te_oud       functie(soup) die zegt of een artikel te oud is om nog in de lijst te kunnen staan,
                 voor sites die het blok weglaten als er niets recents is. Staat het blok op geen
                 van de geprobeerde artikelen en zijn die allemaal te oud, dan is er geen lijst.
                 Is er wel een recent artikel bij, dan blijft het een fout: dan hoort het blok er
                 te staan en is de opmaak waarschijnlijk veranderd
    na_lezen     functie(soup, adres) die de opgehaalde startpagina krijgt als de lijst gelukt is;
                 een eigen site geeft zo zijn voorpagina door voor "wat wij missen"
    zoekdeel     naam van het stukje achter het vraagteken waar het artikelnummer in staat, voor een
                 site waar elk artikel hetzelfde pad heeft (Flashphoto); dat nummer is dan de sleutel
    """
    uitgever = uitgever or site_id
    id_re = re.compile(id_patroon) if id_patroon else None

    def artikelen_uit(gevonden, pagina_url):
        uit, gezien = [], set()
        for href, kop in gevonden:
            adres = net_adres(pagina_url, href or '', zoekdeel)
            titel = _kop(kop)
            if not adres or not titel:
                continue
            pad = urlsplit(adres).path
            m = id_re.search(pad) if id_re else None
            if zoekdeel:
                sleutel = parse_qs(urlsplit(adres).query)[zoekdeel][0]
            else:
                sleutel = m.group(1) if m else unquote(pad.rstrip('/').rsplit('/', 1)[-1])
            if not sleutel or sleutel in gezien:
                continue
            gezien.add(sleutel)
            stukken = [unquote(s) for s in pad.split('/') if s]
            uit.append({
                'positie': len(uit) + 1,
                'titel': titel,
                'url': adres,
                'site_id': site_id,
                'uitgever': uitgever,
                'publisher_id': sleutel[:200],
                'premium': False,
                'publicatie_tijd': None,
                'sectie': sectie(stukken) if sectie else None,
            })
            if len(uit) >= TOP:
                break
        return uit

    def lees(haal):
        """Haalt de pagina op met `haal` en leest de lijst. Geeft (artikelen, soup) terug;
        artikelen is None als het blok niet gevonden is."""
        soup = haal(url)
        pagina_url = url
        gevonden = vind(soup)
        if gevonden is None and via_artikel:
            kandidaten = via_artikel(soup) or []
            if isinstance(kandidaten, str):
                kandidaten = [kandidaten]
            adressen = [a for a in (net_adres(url, k) for k in kandidaten) if a]
            alles_te_oud = bool(te_oud and adressen)
            for nr, adres in enumerate(adressen, 1):
                print(f'  Lijst staat op een artikelpagina: {adres}')
                soup = haal(adres)
                pagina_url = adres
                gevonden = vind(soup)
                if gevonden is not None:
                    break
                alles_te_oud = alles_te_oud and te_oud(soup)
                if nr < len(adressen):
                    print('  Daar staat de lijst niet (mogelijk een artikel voor abonnees); '
                          'het volgende artikel proberen')
            if gevonden is None and alles_te_oud:
                raise GeenLijst('er is niets recents, dan laat de site het blok weg')
        if gevonden is None:
            return None, soup
        return artikelen_uit(gevonden, pagina_url), soup

    def met_de_browser(adres):
        return haal_pagina_op(adres, wait_selector=wacht_op, klaar_bij_selector=bool(wacht_op))

    def scrape():
        print(f'  Ophalen {naam} ({url})...')
        if not met_browser:
            try:
                artikelen, soup = lees(licht.haal)
                if artikelen:
                    print(f'  ✓ {len(artikelen)} artikelen, zonder browser')
                    if na_lezen and not via_artikel:
                        na_lezen(soup, url)
                    return artikelen
                print('  Zonder browser niets gevonden, nu met de browser')
            except licht.LichtFout as e:
                print(f'  Zonder browser lukte niet ({e}), nu met de browser')

        artikelen, soup = lees(met_de_browser)
        if artikelen is None:
            titel = ' '.join(soup.title.get_text(' ', strip=True).split())[:80] if soup.title else ''
            if is_wachtpagina(titel):
                raise NietBinnen(f'de site zette een wachtpagina voor de lijst (de site toonde: {titel})')
            raise ValueError(
                f"[{naam}] het blok met de meest gelezen verhalen staat niet op {url}\n"
                f"  Koppen op de pagina: {_koppen_op(soup) or '(geen)'}")
        if not artikelen:
            raise GeenLijst('het blok staat op de pagina maar is leeg')
        print(f'  ✓ {len(artikelen)} artikelen')
        if na_lezen and not via_artikel:
            na_lezen(soup, url)
        return artikelen

    return scrape
