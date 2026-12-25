"""ALLEEN VOOR EEN PROEFRONDE, niet samenvoegen: toont het blok en de datum van de eerste verhalen."""
import re

import licht
from sites.lijst import GeenLijst, net_adres
from sites.platforms import _tekst
from sites.proef_algemeen import KOP


def _datum(url):
    try:
        s = licht.haal(url)
    except Exception as e:
        return type(e).__name__
    m = s.select_one('meta[property="article:published_time"], meta[itemprop="datePublished"]')
    if m:
        return m.get('content', '')[:10]
    m = re.search(r'"datePublished":\s*"([^"]{10})', str(s))
    if m:
        return m[1]
    t = s.select_one('time')
    if t:
        return (t.get('datetime') or _tekst(t))[:25]
    m = re.search(r'\b\d{1,2}[ -](?:\w+|\d\d)[ -]20\d\d\b', s.get_text(' '))
    return m[0] if m else '?'


def toon(lijst, basis):
    for href, kop in lijst[:5]:
        u = net_adres(basis, href)
        print(f'    * {_datum(u)} | {kop[:80]} | {u[:100]}')


def met_vind(url, vind, via=None):
    def scrape():
        s = licht.haal(url)
        r, p = vind(s), url
        for a in (via(s) if r is None and via else []):
            p = net_adres(url, a)
            r = vind(licht.haal(p))
            if r is not None:
                break
        if not r:
            raise GeenLijst('niets')
        toon(r, p)
        return [{'titel': k, 'url': h} for h, k in r]
    return scrape


def blok(url, kies, artikel=False):
    def scrape():
        s = licht.haal(url)
        if artikel:
            a = next(a['href'] for a in s.find_all('a', href=re.compile(r'/2026/12/[a-z0-9-]+-')))
            s = licht.haal(net_adres(url, a))
        for h in s.find_all(['h2', 'h3', 'h4', 'div', 'span']):
            if len(_tekst(h)) < 40 and KOP.search(_tekst(h)) and not h.find_parent('nav'):
                o = h
                while o and len([1 for a in o.find_all('a', href=True) if len(_tekst(a)) > 15]) < 3:
                    o = o.parent
                html = re.sub(r'\s+', ' ', re.sub(r'<svg.*?</svg>|<img[^>]*>|<path[^>]*>', '', str(o), flags=re.S))
                print('  OUDER', o.parent.name, o.parent.get('class'), o.parent.get('id'))
                for i in range(0, min(len(html), 2600), 170):
                    print('  HTML', html[i:i + 170])
                toon([(a['href'], _tekst(a)) for a in o.find_all('a', href=True) if len(_tekst(a)) > 15], url)
                return [{'titel': 'x', 'url': url}]
        raise GeenLijst('niets')
    return scrape
