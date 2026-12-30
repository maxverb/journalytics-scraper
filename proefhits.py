"""ALLEEN PROEF, niet samenvoegen. Leest de treffers met de echte platformfuncties en zoekt de datum per verhaal."""
import json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlsplit
from bs4 import BeautifulSoup
import licht
from sites import platforms as P
from sites.platforms import _tekst

PUB = ['https://www.hartvanwaddinxveen.nl/', 'https://www.hartvanzuidplas.nl/', 'https://www.hartvanlansingerland.nl/',
       'https://www.allesoverkatwijk.nl/', 'https://www.deleidenaar.nl/', 'https://www.grootvoorschoten.nl/',
       'https://www.noordwijkerhoutsweekblad.nl/', 'https://www.dewassenaarsekrant.nl/', 'https://www.voorschotensekrant.nl/',
       'https://www.dehillegommer.nl/', 'https://www.deteylinger.nl/', 'https://www.goudsepost.nl/', 'https://www.hetkontakt.nl/klaroen']
LOS = {'https://www.regiovoorneaanzee.nl/': r'^meest gelezen', 'https://112rotterdam.nl/': r'^meest gelezen',
       'https://112ridderkerk.nl/': r'^meest gelezen', 'https://112schiedam.nl/': r'^meest gelezen',
       'https://112-rijnmond.nl/': r'^popular', 'https://www.linqmedia.nl/nissewaard': r'^meest gelezen'}
XY = ['https://www.dordrechtsdagblad.nl/', 'https://www.westlandsdagblad.nl/', 'https://www.katwijksdagblad.nl/',
      'https://www.haagsdagblad.nl/']


def datum(u):
    try:
        s = licht.haal(u)
    except Exception as e:
        return type(e).__name__
    h = str(s)
    m = re.search(r'"datePublished"\s*:\s*"([^"]{10,25})', h) or re.search(r'published_time"[^>]*content="([^"]+)', h) or re.search(r'content="([^"]+)"[^>]*published_time', h) or re.search(r'datetime="(20[^"]+)"', h)
    if m:
        return m.group(1)[:16]
    m = re.search(r'\b\d{1,2} (jan|feb|maart|mrt|apr|mei|juni|jun|juli|jul|aug|sep|okt|nov|dec)[a-z.]*( 20\d\d)?', s.get_text(' '), re.I)
    return m.group(0) if m else '?'


def toon(url, lijst, extra=''):
    r = [f'T ## {url} {extra} n={len(lijst) if lijst is not None else None}']
    for h, k in (lijst or [])[:10]:
        u = urljoin(url, h)
        r.append(f'T   {datum(u)} | {k[:80]} | {urlsplit(u).path[:90]}')
        time.sleep(.5)
    print('\n'.join(r), flush=True)


def pub(url):
    s = licht.haal(url)
    koppen = [f'{h.name}:{_tekst(h)}' for h in s.find_all(['h2', 'h3', 'h4', 'h5', 'button', 'span', 'div']) if re.match(r'^(meest|best)', _tekst(h), re.I) and len(_tekst(h)) < 40]
    print('T KOPPEN', url, koppen[:6], 'extern', sorted({urlsplit(a['href']).netloc for a in s.find_all('a', href=True) if a['href'].startswith('http')} - {urlsplit(url).netloc})[:40], flush=True)
    toon(url, P.pubble(s), 'voorpagina')
    for a in P.pubble_artikelen(s, 2):
        u = urljoin(url, a)
        x = licht.haal(u)
        l = P.pubble(x)
        if l:
            toon(url, l, 'artikel ' + u)
            break
        print('T    geen op artikel', u, l, flush=True)


def los(url, kop):
    s = licht.haal(url)
    for h in s.find_all(['h2', 'h3', 'h4', 'h5', 'span', 'div', 'a', 'button', 'p']):
        if re.match(kop, _tekst(h), re.I) and len(_tekst(h)) < 40:
            o = h
            while o.parent is not None and len(o.find_all('a', href=True)) < 3:
                o = o.parent
            print('T BLOK', url, re.sub(r'\s+', ' ', str(o))[:3000], flush=True)
            toon(url, [(a['href'], _tekst(a)) for a in o.find_all('a', href=True) if len(_tekst(a)) > 15])
            return
    print('T GEEN', url, flush=True)


def veilig(f, *a):
    try:
        f(*a)
    except Exception as e:
        print('T FOUT', a, type(e).__name__, str(e)[:120], flush=True)


with ThreadPoolExecutor(12) as p:
    for u in PUB:
        p.submit(veilig, pub, u)
    for u, k in LOS.items():
        p.submit(veilig, los, u, k)
    for u in XY:
        p.submit(veilig, lambda u: toon(u, P.xyto_dagblad(licht.haal(u))), u)
