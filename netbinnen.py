"""Net binnen: wat een uitgever zelf als nieuw toont op een pagina die toch al wordt opgehaald.

De gemeentepagina's van het AD, De Gelderlander, de Stentor en Tubantia hebben naast "Meest
gelezen" een blok "Net binnen" met de vijf nieuwste verhalen voor die gemeente en het tijdstip
erbij. Dat blok staat in dezelfde HTML als de lijst, dus het kost geen extra aanvraag. De scraper
van de pagina leest het uit en legt het hier neer; main.py stuurt het mee met de lijst.

Zo is te zien wat een concurrent publiceert voordat het in een meest-gelezen-lijst komt, en hoe
lang dat duurt. Het zijn hooguit vijf verhalen per pagina per meting: publiceert een titel er in
de tijd tussen twee metingen meer voor dezelfde gemeente, dan ontbreken de oudste.
"""
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from cleaning import haal_publisher_id, haal_sectie, is_premium, verwerk_titel

NL = ZoneInfo('Europe/Amsterdam')
MAX = 10

_per_bron = {}


def onthoud(site_id, verhalen):
    _per_bron[site_id] = list(verhalen or [])[:MAX]


def neem(site_id):
    """Geeft wat er voor deze bron is onthouden en vergeet het."""
    return _per_bron.pop(site_id, [])


def moment(tekst, nu=None):
    """Het tijdstip dat de uitgever bij een verhaal zet. Vandaag is dat een tijd ('08:15'),
    daarvoor een datum ('13-12'). Geeft (tijdstip in UTC, dag) terug; wat onbekend is, is None."""
    nu = (nu or datetime.now(timezone.utc)).astimezone(NL)
    tekst = (tekst or '').strip()
    m = re.fullmatch(r'(\d{1,2})[:.](\d{2})', tekst)
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        t = nu.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if t > nu + timedelta(minutes=15):       # een tijd die nog moet komen was gisteren
            t -= timedelta(days=1)
        return t.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), t.strftime('%Y-%m-%d')
    m = re.fullmatch(r'(\d{1,2})-(\d{1,2})', tekst)
    if m:
        try:
            dag = nu.date().replace(month=int(m.group(2)), day=int(m.group(1)))
        except ValueError:
            return None, None
        if dag > nu.date() + timedelta(days=1):  # 31-12 gelezen op 1 januari
            dag = dag.replace(year=dag.year - 1)
        return None, dag.isoformat()
    return None, None


def uit_dpg_pagina(soup, basis, site_id, uitgever, nu=None):
    """Leest het blok "Net binnen" van een gemeentepagina van een DPG-titel."""
    blok = soup.find(attrs={'aria-label': 'Net binnen'}) if soup is not None else None
    if blok is None:
        return []
    uit, gezien = [], set()
    for item in blok.select('li'):
        link = item.select_one('a.ankeiler__link[href]')
        kop = item.select_one('.ankeiler__title')
        ruw = kop.get_text(strip=True) if kop else (link.get('data-topic', '') if link else '')
        if not link or not ruw:
            continue
        url = link['href']
        if not url.startswith('http'):
            url = f'{basis}{url}'
        pub_id = haal_publisher_id(url, site_id)
        if not pub_id or pub_id in gezien:
            continue
        gezien.add(pub_id)
        stempel = item.select_one('time')
        tijd, dag = moment(stempel.get_text(strip=True) if stempel else '', nu)
        uit.append({
            'titel': verwerk_titel(ruw),
            'url': url,
            'uitgever': uitgever,
            'publisher_id': pub_id,
            'premium': bool(item.select_one('.premium__text')) or is_premium(ruw),
            'sectie': haal_sectie(url, site_id),
            'publicatie_tijd': tijd,
            'publicatie_dag': dag,
        })
        if len(uit) >= MAX:
            break
    return uit
