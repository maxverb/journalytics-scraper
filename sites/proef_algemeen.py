"""ALLEEN VOOR EEN PROEFRONDE, niet samenvoegen. Zoekt op een onbekende site naar een leeslijst."""
import re
import urllib.robotparser
from urllib.parse import urljoin, urlsplit

import requests

import licht
from browser import haal_pagina_op
from sites.lijst import GeenLijst, net_adres
from sites.platforms import _tekst

KOP = re.compile(r'^(het )?(meest|best|veel|nu populair|populair|trending|top ?(5|10)\b|most (read|popular))', re.I)
NIET = re.compile(r'^meest recent|^veel?(gestelde| succes|zijdig)|^best(e|uur|el)', re.I)


def zoek(soup):
    for h in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'span', 'div', 'p', 'strong', 'a', 'button']):
        t = _tekst(h)
        if not t or len(t) > 40 or not KOP.search(t) or NIET.search(t) or h.find_parent('nav'):
            continue
        print(f'  KOP {h.name} {t!r}')
        o = h
        for _ in range(6):
            o = o.parent
            if o is None or o.name in ('body', 'html', 'main'):
                break
            links = {}
            for a in o.find_all('a', href=True):
                k = _tekst(a) or a.get('title', '')
                if len(k) > 18:
                    links.setdefault(a['href'], k)
            if len(links) >= 3:
                print(f"  LIJST kop={t!r} blok={o.name}.{'.'.join(o.get('class') or [])[:80]} links={len(links)}")
                for u, k in list(links.items())[:3]:
                    print(f'    - {k[:90]} | {u[:110]}')
                return list(links.items())
    return None


def artikel(soup, url):
    """Het eerste adres op dezelfde site met een lange kop en een lang laatste padstuk."""
    for a in soup.find_all('a', href=True):
        u = net_adres(url, a['href'])
        if u and urlsplit(u).netloc.replace('www.', '') == urlsplit(url).netloc.replace('www.', '') \
                and u.rstrip('/').rsplit('/', 1)[-1].count('-') >= 3 and len(_tekst(a)) > 25:
            return u


def maak(url):
    def scrape():
        rp = urllib.robotparser.RobotFileParser()
        r = requests.get(urljoin(url, '/robots.txt'), timeout=10, headers={'User-Agent': licht.AGENT})
        rp.parse(r.text.splitlines() if r.ok and 'html' not in r.headers.get('content-type', '') else [])
        if not rp.can_fetch('*', url):
            raise GeenLijst('ROBOTS verbiedt ophalen')
        soup, uit = None, None
        try:
            soup = licht.haal(url)
            uit = zoek(soup)
        except Exception as e:
            print(f'  licht: {type(e).__name__} {str(e)[:80]}')
        if not uit:
            soup = haal_pagina_op(url)
            print(f"  TITEL {_tekst(soup.title) if soup.title else None!r} links={len(soup.find_all('a'))}")
            uit = zoek(soup)
        if not uit:
            a = artikel(soup, url)
            if a and rp.can_fetch('*', a):
                print(f'  ARTIKEL {a}')
                uit = zoek(haal_pagina_op(a))
        if not uit:
            raise GeenLijst('niets gevonden')
        return [{'positie': i, 'titel': k, 'url': net_adres(url, u) or u} for i, (u, k) in enumerate(uit[:10], 1)]
    return scrape
