"""Tijdelijke proef: hoeveel artikellinks staan er op de voorpagina, zonder en met browser?"""
import re
from collections import Counter
from urllib.parse import urljoin, urlparse
import eigen, licht
from browser import BrowserSessie, haal_pagina_op
def toon(site, soup, adres, hoe):
    net = urlparse(site['basis']).netloc
    paden = {urlparse(urljoin(adres, a['href'])).path for a in soup.find_all('a', href=True)
             if urlparse(urljoin(adres, a['href'])).netloc == net}
    vormen = Counter(re.sub(r'[a-z][^/]{12,}', '<kop>', re.sub(r'\d+', 'N', p)) for p in paden)
    print(f"{site['naam']} {hoe}: {len(eigen.uit_pagina(site, soup, adres))} artikelen, {len(paden)} adressen")
    print('   ', vormen.most_common(14))
with BrowserSessie():
    for site in eigen.EIGEN_SITES:
        for hoe, haal in (('licht', licht.haal), ('browser', haal_pagina_op)):
            try:
                soup = haal(site['basis'])
                toon(site, soup, site['basis'], hoe)
                if 'flevoland' in site['site_id']:
                    html = str(soup)
                    print('   nieuws in html:', len(set(re.findall(r'/nieuws/\d+', html))), len(html),
                          [l.get('href') for l in soup.find_all('link', type=re.compile('rss|atom'))])
                    print('   ', sorted({urlparse(a['href']).path for a in soup.find_all('a', href=True)})[:90])
            except Exception as e:
                print(site['naam'], hoe, type(e).__name__, str(e)[:150])
    f = next(s for s in eigen.EIGEN_SITES if 'flevoland' in s['site_id'])
    for pad in ('/robots.txt', '/nieuws', '/sitemap.xml', '/sitemap-news.xml', '/rss.xml', '/net-binnen'):
        try:
            import requests
            r = requests.get(f['basis'] + pad, timeout=12, headers={'User-Agent': licht.AGENT})
            print(pad, r.status_code, r.url, len(r.text), len(set(re.findall(r'/nieuws/\d+', r.text))), r.text[:500].replace('\n', ' | ') if 'robots' in pad or 'map' in pad else '')
        except Exception as e:
            print(pad, type(e).__name__)
