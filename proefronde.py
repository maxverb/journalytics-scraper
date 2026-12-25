"""Tijdelijke proef: de weekbestanden van Omroep Flevoland."""
import re
from datetime import datetime, timezone
import requests
import licht
print(datetime.now(timezone.utc).isocalendar())
for pad in ('news/week/2026_52', 'news/week/2026_51', 'sport/week/2026_52'):
    r = requests.get(f'https://www.omroepflevoland.nl/sitemap/{pad}.xml', timeout=20, headers={'User-Agent': licht.AGENT})
    t = r.text
    print(pad, r.status_code, len(t), 'urls', t.count('<url>'))
    print(t[:1100]); print('.....'); print(t[-700:])
    ids = [int(x) for x in re.findall(r'\.nl/(?:nieuws|sport)/(\d+)', t)]
    print(len(ids), len(set(ids)), ids[:3], ids[-3:], max(ids or [0]))
    print(sorted(re.findall(r'<(?:lastmod|news:publication_date)>([^<]+)', t))[::15])
