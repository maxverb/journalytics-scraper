"""ALLEEN PROEF, niet samenvoegen. Zoekt op lokale sites naar een leeslijst en kijkt of de site nog leeft."""
import collections, json, os, re, threading, time, urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta
from urllib.parse import urljoin, urlsplit
import requests
from bs4 import BeautifulSoup
import licht
from browser import BrowserSessie, haal_pagina_op, is_wachtpagina
from sites.lijst import net_adres
from sites.platforms import _tekst

KOP = re.compile(r'^(het |de |nu )?(meest|best|veel|populair|trending|top ?(3|5|10)\b|most (read|popular|viewed)|popular|hot\b)', re.I)
NIET = re.compile(r'^(de )?meest(e)? (recent|actueel)|^veel(gestelde| succes|zijdig)|^best(e|uur|el)', re.I)
H = {'User-Agent': licht.AGENT, 'Accept-Language': 'nl-NL,nl;q=0.9'}
NETWERK = ['dagblad010.nl', 'schiedam24.nl', 'gelrenieuws.nl', 'mediatv.nl']


def zoek(soup):
    koppen = []
    for h in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'span', 'div', 'p', 'strong', 'a', 'button', 'li']):
        t = _tekst(h)
        if not t or len(t) > 40 or not KOP.search(t) or NIET.search(t) or h.find_parent('nav'):
            continue
        koppen.append(t)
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
            if len(links) >= 2:
                return {'kop': t, 'blok': f"{o.name}.{'.'.join(o.get('class') or [])[:70]}", 'n': len(links),
                        'items': [(k[:90], u[:130]) for u, k in list(links.items())[:5]],
                        'tekst': _tekst(o)[:300]}, koppen
    return None, koppen


def artikelen(soup, url):
    uit = []
    host = urlsplit(url).netloc.replace('www.', '')
    for a in soup.find_all('a', href=True):
        u = net_adres(url, a['href'])
        if u and urlsplit(u).netloc.replace('www.', '') == host and u not in uit \
                and u.rstrip('/').rsplit('/', 1)[-1].count('-') >= 3 and len(_tekst(a) or a.get('title', '')) > 20:
            uit.append(u)
    return uit


def feed(basis, rp):
    for pad in ('/feed/', '/rss', '/rss.xml', '/feed'):
        u = urljoin(basis, pad)
        if not rp.can_fetch('*', u):
            continue
        try:
            r = requests.get(u, timeout=10, headers=H)
            d = [parsedate_to_datetime(x) for x in re.findall(r'<pubDate>(?:<!\[CDATA\[)?\s*([^<\]]+)', r.text)]
        except Exception:
            continue
        if d:
            d = [x if x.tzinfo else x.replace(tzinfo=timezone.utc) for x in d]
            nu = datetime.now(timezone.utc)
            return {'nieuwste': max(d).date().isoformat(), 'week': sum(x > nu - timedelta(days=7) for x in d), 'in_feed': len(d)}
    return None


def robots(basis):
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = requests.get(urljoin(basis, '/robots.txt'), timeout=10, headers=H)
        rp.parse(r.text.splitlines() if r.ok and 'html' not in r.headers.get('content-type', '') else [])
    except Exception:
        rp.parse([])
    return rp


def start(adres):
    fout = ''
    for u in ([f'https://www.{adres}', f'https://{adres}'] if adres.split('/')[0].count('.') == 1 else [f'https://{adres}']):
        try:
            r = requests.get(u, timeout=12, headers=H)
            return r, ''
        except Exception as e:
            fout = type(e).__name__
    return None, fout


def bekijk(naam, adressen):
    uit = {'naam': naam, 'poging': []}
    for adres in adressen:
        r, fout = start(adres)
        if r is None:
            uit['poging'].append(f'{adres}: {fout}')
            continue
        uit.update(url=r.url, code=r.status_code)
        rp = robots(r.url)
        if not rp.can_fetch('*', r.url):
            uit['stand'] = 'ROBOTS'
            return uit
        soup = BeautifulSoup(r.content, 'html.parser')
        uit['titel'] = (_tekst(soup.title) if soup.title else '')[:90]
        uit['feed'] = feed(r.url, rp)
        pogingen, koppen = [('voor', r.url, soup)], []
        if r.status_code < 400:
            lijst, k = zoek(soup)
            koppen += k
            if lijst:
                uit.update(stand='LIJST', hoe='html voorpagina', **lijst)
                return uit
        try:
            soup = haal_pagina_op(r.url)
        except Exception as e:
            uit.update(stand='FOUT', fout=f'{type(e).__name__} {str(e)[:80]}')
            return uit
        t = _tekst(soup.title) if soup.title else ''
        if is_wachtpagina(t):
            uit.update(stand='WACHTPAGINA', titel=t[:60])
            return uit
        uit['titel'] = t[:90] or uit['titel']
        lijst, k = zoek(soup)
        koppen += k
        if lijst:
            uit.update(stand='LIJST', hoe='browser voorpagina', **lijst)
            return uit
        arts = artikelen(soup, r.url)
        uit['artikelen'] = len(arts)
        for a in [x for x in arts if rp.can_fetch('*', x)][:2]:
            time.sleep(1)
            try:
                s2 = haal_pagina_op(a)
            except Exception:
                continue
            uit['voorbeeld'] = a
            lijst, k = zoek(s2)
            koppen += k
            if lijst:
                uit.update(stand='LIJST', hoe='browser artikel', **lijst)
                return uit
        uit.update(stand='GEEN LIJST', koppen=sorted(set(koppen))[:4])
        return uit
    uit['stand'] = 'BESTAAT NIET'
    return uit


def main():
    groepen = collections.OrderedDict()
    for r in open('kandidaten.txt', encoding='utf-8'):
        if '|' in r:
            naam, adr = r.strip().split('|')
            groepen.setdefault('.'.join(adr.split()[0].split('/')[0].split('.')[-2:]), []).append((naam, adr.split()))
    deel, van = int(os.environ.get('DEEL', '0')), int(os.environ.get('VAN', '1'))
    groepen = collections.OrderedDict(list(groepen.items())[deel::van])
    alles, slot = [], threading.Lock()

    def werk(groep):
        with BrowserSessie(lui=True):
            for naam, adr in groep:
                try:
                    u = bekijk(naam, adr)
                except Exception as e:
                    u = {'naam': naam, 'stand': 'FOUT', 'fout': f'{type(e).__name__} {str(e)[:100]}'}
                with slot:
                    alles.append(u)
                    json.dump(alles, open('verken.json', 'w'), ensure_ascii=False, indent=1)
                time.sleep(1)
    with ThreadPoolExecutor(5) as p:
        list(p.map(werk, groepen.values()))
    for d in (NETWERK if deel == 0 else []):
        r, _ = start(d)
        if r is not None:
            s = BeautifulSoup(r.content, 'html.parser')
            print('NETWERK', d, sorted({urlsplit(a['href']).netloc for a in s.find_all('a', href=True) if a['href'].startswith('http')})[:60])
    json.dump(alles, open('verken.json', 'w'), ensure_ascii=False, indent=1)
    for u in sorted(alles, key=lambda u: (u.get('stand', ''), u['naam'])):
        print(f"{u.get('stand')}|{u['naam']}|{u.get('url', '')}|{u.get('code', '')}|{u.get('titel', '')}|feed={u.get('feed')}|art={u.get('artikelen', '')}|{u.get('hoe', '')}|{u.get('kop', '')}|{u.get('blok', '')}|{u.get('koppen', '')}{u.get('fout', '')}")
        for k, a in u.get('items', []):
            print(f'      - {k} | {a}')


main()
