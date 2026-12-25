"""Tijdelijke proef: hoe ziet de nieuws-sitemap van Omroep Flevoland eruit?"""
import re
import requests
import licht
for pad in ('news', 'sport'):
    r = requests.get(f'https://www.omroepflevoland.nl/sitemap/{pad}.xml', timeout=20, headers={'User-Agent': licht.AGENT})
    t = r.text
    print(pad, r.status_code, r.headers.get('content-type'), len(t), 'urls', t.count('<url>'), 'sitemaps', t.count('<sitemap>'))
    print(t[:1800]); print('.....'); print(t[-900:])
    ids = [int(x) for x in re.findall(r'/(?:nieuws|sport)/(\d+)', t)]
    print(len(ids), ids[:5], ids[-5:], max(ids or [0]))
    print(sorted(re.findall(r'<(?:lastmod|news:publication_date)>([^<]+)', t))[-60::12])
